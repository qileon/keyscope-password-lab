'use strict';
(() => {
  const $ = id => document.getElementById(id);
  let token = '', alphabets = {}, dictionary = [], method = 'brute_force';
  let active = false, connected = false, changing = false, epoch = 0, finishedKey = '', toastTimer;
  const titles = {ready:'Ready when you are.',running:'Putting guesses to work.',found:'Found. An exact match.',not_found:'Not found in this search.',stopped:'Stopped by you.',error:'The experiment was interrupted.'};
  const help = {brute_force:'Generates candidates from your selected alphabet, shortest first.',dictionary:'Tests 64 built-in entries followed by your custom words. Duplicates are removed.',word_number:'Tests your base words, then appends numeric combinations. For example: luna + 123.'};
  const number = value => Number(value).toLocaleString('en-US');
  function toast(message) { clearTimeout(toastTimer); $('toast').textContent = message; $('toast').hidden = false; toastTimer = setTimeout(() => {$('toast').hidden = true;}, 3500); }
  function setError(message = '') { $('form-error').textContent = message; $('form-error').hidden = !message; }
  function words() { return [...new Set($('custom-words').value.split(/\r?\n/).map(w => w.trim()).filter(Boolean))]; }
  function page(name) {
    if (!['lab','learn'].includes(name)) name = 'lab';
    $('lab-page').hidden = name !== 'lab'; $('learn-page').hidden = name !== 'learn';
    $('breadcrumb').textContent = name === 'lab' ? 'Password lab' : 'How it works';
    document.querySelectorAll('[data-page]').forEach(button => { const selected = button.dataset.page === name; button.classList.toggle('active',selected); if (selected) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current'); });
    if (location.hash !== `#${name}`) history.replaceState(null,'',`#${name}`);
  }
  function selectMethod(next) {
    method = next;
    document.querySelectorAll('[data-method]').forEach(button => { const selected = button.dataset.method === method; button.classList.toggle('selected',selected); button.setAttribute('aria-pressed',String(selected)); });
    $('brute-options').hidden = method !== 'brute_force'; $('word-options').hidden = method === 'brute_force'; $('suffix-option').hidden = method !== 'word_number';
    $('max-length').disabled = method !== 'brute_force'; $('charset').disabled = method !== 'brute_force'; $('suffix-digits').disabled = method !== 'word_number';
    $('method-help').textContent = help[method]; preview();
  }
  function preview() {
    const target = $('password').value;
    $('password-length').textContent = `${Array.from(target).length} characters`;
    if (!connected) return;
    let count = 0n, warning = '';
    const custom = words();
    if (method === 'brute_force') {
      const alphabet = alphabets[$('charset').value] || '';
      const length = Number($('max-length').value);
      if (!Number.isInteger(length) || length < 1 || length > 12) warning = 'Choose a maximum length from 1 to 12.';
      else for(let size = 1; size <= length; size++) count += BigInt(alphabet.length) ** BigInt(size);
      if (target && Array.from(target).length > length) warning = `This password is longer than the selected length limit of ${length}. No guesses will be executed.`;
      if (target && Array.from(target).some(char => !alphabet.includes(char))) warning = 'This password includes characters outside the selected alphabet. No guesses will be executed.';
    } else if (method === 'dictionary') count = BigInt(new Set([...dictionary,...custom]).size);
    else {
      const digits = Number($('suffix-digits').value);
      if (!custom.length) warning = 'Add a base word below to guide the search. Try luna for the example.';
      else if (Number.isInteger(digits) && digits >= 1 && digits <= 6) {
        let suffixes = 1n; for(let size = 1; size <= digits; size++) suffixes += 10n ** BigInt(size);
        count = BigInt(custom.length) * suffixes;
      } else warning = 'Choose a numeric suffix length from 1 to 6.';
    }
    if (custom.length > 200 || custom.some(w => Array.from(w).length > 128)) warning = 'Use up to 200 words, each at most 128 characters.';
    const budget = Number($('max-attempts').value);
    if (!warning && Number.isInteger(budget) && budget > 0 && count > BigInt(budget)) warning = 'The full search exceeds the attempt budget. Only part of it may be tested.';
    $('scope-preview').classList.toggle('warning',!!warning);
    $('scope-note').textContent = warning || `${count.toLocaleString('en-US')} possible candidates within the selected search space.`;
  }
  async function api(path, payload) {
    const response = await fetch(path, {method:payload === undefined ? 'GET' : 'POST',cache:'no-store',credentials:'omit',headers:{'X-Keyscope-Token':token,...(payload === undefined ? {} : {'Content-Type':'application/json'})},...(payload === undefined ? {} : {body:JSON.stringify(payload)})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'The local engine could not complete this request.');
    return data;
  }
  function controls() {
    $('settings').disabled = active || changing || !connected;
    $('run').disabled = active || changing || !connected;
    $('stop').disabled = !active || !connected;
    document.querySelectorAll('[data-example]').forEach(button => {button.disabled = active || changing || !connected;});
    ['reset','clear-session'].forEach(id => {$(id).disabled = changing || !connected;});
  }
  function render(state) {
    active = state.active;
    controls();
    const status = state.status;
    document.body.className = `status-${status}`;
    $('status-chip').textContent = {ready:'READY',running:'RUNNING',found:'MATCH FOUND',not_found:'NOT FOUND',stopped:'STOPPED',error:'INTERRUPTED'}[status];
    $('result-title').textContent = titles[status];
    $('result-message').textContent = status === 'ready' ? 'Choose a test password and run your first experiment.' : status === 'running' ? 'Python is generating and comparing real candidates in the background.' : state.message;
    $('candidate').textContent = state.candidate || '····';
    $('attempts').textContent = number(state.attempts);
    $('elapsed').textContent = state.elapsed > 0 && state.elapsed < 0.01 ? state.elapsed.toFixed(5) : state.elapsed.toFixed(3);
    $('rate').textContent = number(Math.round(state.rate));
    const percent = state.budget ? Math.min(100,state.attempts / state.budget * 100) : 0;
    $('progress-fill').style.width = `${percent}%`;
    $('progress').setAttribute('aria-valuenow',percent.toFixed(2));
    $('progress-percent').textContent = `${percent.toFixed(percent === 0 ? 0 : 1)}%`;
    $('progress-note').textContent = status === 'ready' ? 'No search started' : `${number(state.attempts)} / ${number(state.budget)} candidate budget`;
    $('result-notice').hidden = ['ready','running'].includes(status);
    $('result-notice').textContent = status === 'found' ? `A real candidate matched after ${number(state.attempts)} executed comparisons.` : 'This result describes this experiment only. It does not establish password security.';
    if (!['ready','running'].includes(status)) {
      const key = `${status}:${state.attempts}:${state.elapsed}`;
      if (key !== finishedKey) { $('announcement').textContent = `${titles[status]} ${number(state.attempts)} comparisons.`; finishedKey = key; }
    }
  }
  async function reset() {
    epoch++;
    changing = true; controls();
    try {
      const state = await api('/api/reset',{});
      HTMLFormElement.prototype.reset.call($('experiment')); $('password').value = ''; $('custom-words').value = '';
      $('password').type = 'password'; $('toggle-password').textContent = 'Show'; $('toggle-password').setAttribute('aria-label','Show password');
      $('example-note').textContent = 'Session cleared. Choose an example to start again.';
      selectMethod('brute_force'); setError(); render(state); return state;
    } finally {changing = false; controls();}
  }
  async function example(name) {
    if (active) return;
    await reset(); page('lab');
    if (name === 'numeric') { $('password').value = '1234'; $('example-note').textContent = 'Example loaded: a four-digit password.'; }
    if (name === 'dictionary') { selectMethod('dictionary'); $('password').value = 'hello123'; $('example-note').textContent = 'Example loaded: entry 18 in the built-in dictionary.'; }
    if (name === 'hybrid') { selectMethod('word_number'); $('password').value = 'luna123'; $('custom-words').value = 'luna'; $('example-note').textContent = 'Example loaded: base word luna, with numeric endings.'; }
    preview();
  }
  $('experiment').addEventListener('submit', async event => {
    event.preventDefault(); if (active || changing || !connected) return;
    setError(); epoch++; active = true; controls();
    const payload = {password:$('password').value,method,charset:$('charset').value,max_length:method === 'brute_force' ? Number($('max-length').value) : 4,max_attempts:Number($('max-attempts').value),max_seconds:Number($('max-seconds').value),custom_words:method === 'brute_force' ? [] : words(),suffix_digits:method === 'word_number' ? Number($('suffix-digits').value) : 3};
    try { render(await api('/api/start',payload)); }
    catch(error) {active = false; controls(); setError(error.message);}
  });
  $('stop').addEventListener('click', async () => {epoch++; try {render(await api('/api/stop',{}));} catch(error) {setError(error.message);} });
  ['reset','clear-session'].forEach(id => $(id).addEventListener('click',async () => {try {await reset(); toast('Session cleared on this computer.');} catch(error) {setError(error.message);} }));
  document.querySelectorAll('[data-method]').forEach(button => button.addEventListener('click',() => selectMethod(button.dataset.method)));
  document.querySelectorAll('[data-page],[data-goto]').forEach(button => button.addEventListener('click',() => page(button.dataset.page || button.dataset.goto)));
  document.querySelectorAll('[data-example]').forEach(button => button.addEventListener('click',() => example(button.dataset.example).catch(error => setError(error.message))));
  $('toggle-password').addEventListener('click',() => {const show = $('password').type === 'password'; $('password').type = show ? 'text' : 'password'; $('toggle-password').textContent = show ? 'Hide' : 'Show'; $('toggle-password').setAttribute('aria-label',show ? 'Hide password' : 'Show password');});
  $('settings').addEventListener('input',event => {if (!active) {if (event.target.id === 'password') $('example-note').textContent = 'Your test input is only compared with local candidates.'; setError(); preview();}});
  window.addEventListener('hashchange',() => page(location.hash.slice(1)));
  async function poll() {
    const revision = epoch;
    try {
      const state = await api('/api/state');
      if (revision === epoch) {connected = true; $('connection-label').textContent = 'Python engine connected'; render(state);}
    } catch(error) {connected = false; $('connection-label').textContent = 'Engine disconnected'; controls(); setError('Local engine disconnected. Keep the Python terminal running, then reload this page.');}
    setTimeout(poll, active ? 100 : 800);
  }
  async function init() {
    controls(); page(location.hash.slice(1));
    try {
      const response = await fetch('/api/bootstrap',{cache:'no-store'}); const data = await response.json();
      if (!response.ok) throw new Error('Connection failed');
      token = data.token; alphabets = data.alphabets; dictionary = data.dictionary; connected = true;
      $('connection-label').textContent = 'Python engine connected'; selectMethod('brute_force'); controls(); poll();
    } catch(error) {setError('Start the app with python app.py, then open the local address printed in the terminal.');}
  }
  init();
})();
