'use strict';

(() => {
 const byId = id => document.getElementById(id);
 const dialog = byId('gmailDialog'), resultList = byId('gmailResults');
 const detail = byId('gmailMessage'), generated = byId('gmailGenerated');
 const status = byId('gmailStatus'), setup = byId('gmailSetup'), search = byId('gmailSearch');
 const searchBox = byId('gmailQuery'), disconnect = byId('gmailDisconnect');
 const controls = ['gmailSearchButton', 'gmailSummary', 'gmailDraft', 'gmailDisconnect', 'gmailCheck'];
 let messageId = null, revision = 0;

 function eraseMessage() {
  messageId = null;
  detail.hidden = true;
  for (const id of ['gmailSubject', 'gmailSender', 'gmailText']) byId(id).textContent = '';
  generated.value = '';
  generated.hidden = true;
 }

 function clear() {
  ++revision;
  searchBox.value = '';
  search.hidden = true;
  disconnect.hidden = true;
  setup.hidden = true;
  status.textContent = '';
  resultList.replaceChildren();
  eraseMessage();
  for (const id of controls) byId(id).disabled = false;
 }

 async function operation(progress, task, show) {
  const version = ++revision;
  status.textContent = progress;
  for (const id of controls) byId(id).disabled = true;
  try {
   const data = await task();
   if (version !== revision || !dialog.open) return;
   show(data);
  } catch (err) {
   if (version === revision && dialog.open) status.textContent = err.message;
  } finally {
   if (version === revision) for (const id of controls) byId(id).disabled = false;
  }
 }

 function check() {
  search.hidden = true;
  disconnect.hidden = true;
  setup.hidden = false;
  resultList.replaceChildren();
  eraseMessage();
  operation('Checking Gmail connection…', () => api('gmail/status'), data => {
   status.textContent = data.connected ? 'Connected: ' + data.email : 'Gmail is not connected.';
   setup.hidden = data.connected;
   search.hidden = !data.connected;
   disconnect.hidden = !data.connected;
  });
 }

 byId('gmailOpen').onclick = () => {
  byId('settings').close();
  clear();
  dialog.showModal();
  check();
 };
 byId('gmailClose').onclick = () => dialog.close();
 byId('gmailCheck').onclick = check;
 dialog.addEventListener('close', clear);

 byId('gmailDisconnect').onclick = () => {
  if (!confirm('Remove the Gmail connection from this Alfred installation?')) return;
  operation('Removing connection…', () => api('gmail/disconnect', {}), () => {
   clear();
   setup.hidden = false;
   status.textContent = 'Disconnected on this device. To revoke account access, use Google Account settings.';
  });
 };

 search.onsubmit = e => {
  e.preventDefault();
  resultList.replaceChildren();
  eraseMessage();
  operation('Searching Gmail…', () => api('gmail/search', {query: searchBox.value.trim()}), data => {
   status.textContent = data.messages.length ? 'Select an email to read it.' : 'No matching emails.';
   for (const message of data.messages) {
    const item = document.createElement('li'), button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = message.subject + (message.sender ? ' · ' + message.sender : '');
    button.onclick = () => {
     eraseMessage();
     operation('Opening email…', () => api('gmail/messages/' + encodeURIComponent(message.id)), data => {
      messageId = data.id;
      byId('gmailSubject').textContent = data.subject;
      byId('gmailSender').textContent = [data.sender, data.date].filter(Boolean).join(' · ');
      byId('gmailText').textContent = data.text;
      detail.hidden = false;
      status.textContent = data.snippet_only ? 'Showing Gmail’s preview only.' : 'Showing plain text, up to 6,000 characters.';
     });
    };
    item.append(button);
    resultList.append(item);
   }
  });
 };

 function write(action) {
  if (!messageId) return;
  generated.hidden = true;
  generated.value = '';
  operation('Asking Gemini…', () => api('gmail/messages/' + encodeURIComponent(messageId) + '/write', {action}), data => {
   status.textContent = action === 'draft' ? 'Draft ready to review and copy. Nothing was sent.' : 'Summary ready.';
   generated.value = data.text;
   generated.hidden = false;
   generated.focus();
  });
 }

 byId('gmailSummary').onclick = () => write('summarize');
 byId('gmailDraft').onclick = () => write('draft');

 // A 401 in the shared API helper or a sign-out must also hide mail already on screen.
 new MutationObserver(() => {
  if (byId('shell').hidden && dialog.open) {
   dialog.close();
   clear();
  }
 }).observe(byId('shell'), {attributes: true, attributeFilter: ['hidden']});
})();
