"""Conservative UTF-8 byte limits, not provider token guarantees."""
import json
class ContextBudgetError(ValueError):
    def __init__(self):
        super().__init__('This conversation exceeds the configured context budget. Your history is saved. Start a new chat with the current goal and constraints.')
def complete_history(history,secrets=()):
    from alfred.agent.conversation_context import clean
    result=clean(history,secrets)
    if len(json.dumps(result,ensure_ascii=False).encode())>64000:raise ContextBudgetError()
    return result
