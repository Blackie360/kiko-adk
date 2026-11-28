"""ADK execution boundary; app-owned authorization remains outside the model.

Fresh in-memory ADK sessions per invocation; durable, sanitized history lives in
app SQLite. No global Google credential environment variables are modified.
"""
import asyncio
import logging
# SDK failures can include raw provider/tool payloads. App records sanitized errors.
for _name in ("google.adk", "google_adk"):
    _logger=logging.getLogger(_name)
    _logger.handlers=[logging.NullHandler()]
    _logger.propagate=False
import inspect
import json
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Generic, TypeVar, get_type_hints
from google import genai
from google.genai import types
from google.adk.agents import LlmAgent
from google.adk.runners import Runner as AdkRunner
from google.adk.sessions import InMemorySessionService
from google.adk.agents.run_config import RunConfig
from google.adk.tools import BaseTool
from google.adk.models.google_llm import Gemini
from pydantic import create_model, ConfigDict

T=TypeVar('T')
@dataclass
class RunContextWrapper(Generic[T]):
    context: T

class ToolContext(RunContextWrapper):
    def __init__(self, context, **kwargs):
        super().__init__(context)

class AppTool:
    def __init__(self, fn):
        self.fn=fn; self.name=fn.__name__; self.description=inspect.getdoc(fn) or self.name
        hints=get_type_hints(fn)
        context_parameter=next(iter(inspect.signature(fn).parameters))
        fields={name:(hints.get(name,str), p.default if p.default is not inspect.Parameter.empty else ...)
                for name,p in inspect.signature(fn).parameters.items() if name!=context_parameter}
        self.arguments=create_model(self.name+'Arguments',__config__=ConfigDict(extra='forbid',strict=True),**fields)

    @property
    def params_json_schema(self):return self.arguments.model_json_schema()

    async def on_invoke_tool(self, wrapper, arguments):
        args=self.arguments.model_validate_json(arguments)
        return await self.fn(wrapper,**args.model_dump())

    def bind(self, context, lock):
        owner=self
        class BoundTool(BaseTool):
            def __init__(self):
                super().__init__(name=owner.name,description=owner.description)
            def _get_declaration(self):
                return types.FunctionDeclaration(name=self.name,description=self.description,
                    parameters_json_schema=owner.arguments.model_json_schema())
            async def run_async(self, *, args, tool_context):
                # ADK may dispatch multiple calls concurrently. Preserve sequential
                # coordinator tool execution; each worker gets its own lock.
                async with lock:
                    result=await owner.on_invoke_tool(RunContextWrapper(context),json.dumps(args))
                    return result if isinstance(result,dict) else {'result':result}
        return BoundTool()

function_tool=AppTool
@dataclass
class ModelSettings:
    parallel_tool_calls: bool=False
@dataclass
class Agent:
    name: str
    instructions: str
    model: object
    tools: list=field(default_factory=list)
    model_settings: ModelSettings=field(default_factory=ModelSettings)

class GeminiClient:
    """Small provider boundary used by settings and evidence-checked summaries.

The responses-shaped interface is local compatibility for existing history
validation, not an OpenAI client or an alternate agent loop.
"""
    def __init__(self, *, api_key, timeout=90, max_retries=0):
        self._genai=genai.Client(api_key=api_key,vertexai=False,http_options=types.HttpOptions(
            timeout=int(timeout*1000),retry_options=types.HttpRetryOptions(attempts=1)))
        self.models=SimpleNamespace(retrieve=self.retrieve)
        self.responses=SimpleNamespace(create=self.create)
    async def retrieve(self, model):
        return await self._genai.aio.models.get(model=model)
    def with_options(self, **kwargs):return self
    async def create(self, *, model,input,instructions='',max_output_tokens=1800,text=None,**kwargs):
        if kwargs:raise ValueError('Unsupported provider option')
        config=types.GenerateContentConfig(system_instruction=instructions,max_output_tokens=max_output_tokens)
        if text:
            config.response_mime_type='application/json'
            config.response_json_schema=text['format']['schema']
        response=await self._genai.aio.models.generate_content(model=model,contents=input,config=config)
        u=response.usage_metadata
        return SimpleNamespace(output_text=response.text or '',usage=SimpleNamespace(
            input_tokens=getattr(u,'prompt_token_count',0) or 0,
            output_tokens=getattr(u,'candidates_token_count',0) or 0,
            total_tokens=getattr(u,'total_token_count',0) or 0,requests=1))
    async def close(self):
        await self._genai.aio.aclose()
        self._genai.close()
    async def __aenter__(self):return self
    async def __aexit__(self,*args):await self.close()

def GeminiModel(*,model,client):
    return Gemini(model=model,client=client._genai)

class Runner:
    @staticmethod
    async def run(agent, input, *, context, max_turns=20):
        history=[{'role':'user','content':input}] if isinstance(input,str) else list(input)
        if not history:raise ValueError('A request is required')
        contents=[]
        for item in history:
            if 'adk_content' in item:
                contents.append(types.Content.model_validate(item['adk_content']))
            elif item.get('role') in ('user','assistant') and isinstance(item.get('content'),str):
                contents.append(types.Content(role='model' if item['role']=='assistant' else 'user',parts=[types.Part(text=item['content'])]))
            else:raise ValueError('Unsupported history format')
        if contents[-1].role!='user':raise ValueError('Last history item must be a user request')
        service=InMemorySessionService();sid=uuid.uuid4().hex
        session=await service.create_session(app_name='kiko',user_id='local',session_id=sid)
        from google.adk.events import Event
        for content in contents[:-1]:
            await service.append_event(session=session,event=Event(invocation_id=uuid.uuid4().hex,
                author='user' if content.role=='user' else 'kiko',content=content))
        lock=asyncio.Lock()
        async def instruction(ctx):return agent.instructions
        # Check the full SDK request every turn, including tool output.
        budget_error=None
        async def budget(callback_context, llm_request):
            nonlocal budget_error
            if len(llm_request.model_dump_json(exclude_none=True).encode())>196608:
                from alfred.agent.context_budget import ContextBudgetError
                budget_error=ContextBudgetError()
                raise budget_error
        adk_agent=LlmAgent(name='kiko',model=agent.model,instruction=instruction,
            tools=[tool.bind(context,lock) for tool in agent.tools],before_model_callback=budget,
            generate_content_config=types.GenerateContentConfig(max_output_tokens=8192))
        runner=AdkRunner(agent=adk_agent,app_name='kiko',session_service=service)
        usage=SimpleNamespace(input_tokens=0,output_tokens=0,total_tokens=0,requests=0)
        saved=list(history);final=None
        stream=runner.run_async(user_id='local',session_id=sid,new_message=contents[-1],
                                run_config=RunConfig(max_llm_calls=max_turns))
        try:
            async for event in stream:
                if event.error_code:
                    if budget_error:raise budget_error
                    raise RuntimeError('Model response failed')
                if event.usage_metadata:
                    u=event.usage_metadata;usage.requests+=1
                    usage.input_tokens+=u.prompt_token_count or 0
                    usage.output_tokens+=u.candidates_token_count or 0
                    usage.total_tokens+=u.total_token_count or 0
                if event.content:
                    saved.append({'adk_content':event.content.model_dump(mode='json',exclude_none=True)})
                if event.is_final_response() and event.content:
                    final=''.join(p.text or '' for p in event.content.parts or [] if not p.thought)
            if not final:raise RuntimeError('Model returned no final text')
            return SimpleNamespace(final_output=final,context_wrapper=SimpleNamespace(usage=usage),to_input_list=lambda:saved)
        finally:
            await stream.aclose()
            await runner.close()
