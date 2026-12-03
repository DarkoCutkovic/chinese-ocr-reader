'use strict';
const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths = {
 library:'<path d="M4 3h6v18H4zM14 3h5v18h-5zM7 7h0M16 7h0"/>',
 bookmark:'<path d="M6 3h12v18l-6-4-6 4z"/>',plus:'<path d="M12 5v14M5 12h14"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5"/>',
 download:'<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',
 back:'<path d="m14 5-7 7 7 7M7 12h14"/>',
 edit:'<path d="m15 3 6 6-12 12H3v-6zM12 6l6 6"/>',
 trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>'
};
function icon(name){return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths[name]||''}</svg>`;}
$$('[data-icon]').forEach(el => el.innerHTML=icon(el.dataset.icon));
const ocrJobs = new Map();
let cropMode=false, cropStart=null, cropArea=null, pollingOCR=false;
const state={docs:[],vocab:[],selected:new Set(),doc:null,page:1,pageData:null,zoom:1,view:'library',entry:null,region:null,pinned:false,lookupSeq:0,pageSeq:0,hoverTimer:null,selectRange:false,anchor:0};
let toastTimer;
function toast(message,error=false){const el=$('#toast');el.textContent=message;el.classList.remove('hidden');el.classList.toggle('error',error);clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.add('hidden'),4500);}
async function api(url,options={}){
 const headers={...(options.body && !(options.body instanceof FormData)?{'Content-Type':'application/json'}:{}),...options.headers};
 const response=await fetch(url,{...options,headers});
 if(response.status===401){showLogin();throw Error('Please sign in.');}
 if(!response.ok){let body;try{body=await response.json();}catch{};throw Error(typeof body?.detail==='string'?body.detail:`Request failed (${response.status}).`);}
 return response.status===204?null:response.json();
}
function showLogin(){$('#login-view').classList.remove('hidden');$('#app').classList.add('hidden');}
async function boot(){try{const session=await api('/api/session');if(!session.authenticated){showLogin();return;}$('#login-view').classList.add('hidden');$('#app').classList.remove('hidden');$('#signout').classList.toggle('hidden',!session.password_required);await refresh();await loadStatus();await route();}catch(e){toast(e.message,true);}}
$('#login-form').onsubmit=async e=>{e.preventDefault();try{await api('/api/session',{method:'POST',body:JSON.stringify({password:$('#password').value})});$('#password').value='';$('#login-error').textContent='';await boot();}catch(e){$('#login-error').textContent=e.message;}};
$('#signout').onclick=async()=>{await api('/api/session',{method:'DELETE'});state.docs=[];state.vocab=[];showLogin();};
async function loadStatus(){const status=await api('/api/status');state.status=status;const messages=[];if(!status.dictionary_entries)messages.push('Dictionary not installed. Run the CC-CEDICT setup command to enable real definitions.');if(!status.ocr_installed)messages.push('OCR is not installed. Selectable-text PDFs work; scanned PDFs remain readable with manual lookup.');const banner=$('#setup-banner');banner.classList.toggle('hidden',!messages.length);banner.textContent=messages.join(' ');$('#system-info').innerHTML=`<p><strong>Dictionary:</strong> ${status.dictionary_entries.toLocaleString()} CC-CEDICT entries.<br><strong>OCR package:</strong> ${status.ocr_installed?'Installed. Models load on first use; page-level errors are reported in the reader.':'Not installed. No scanned text is being recognized.'}<br><strong>Access:</strong> ${status.local_no_password?'Local development, without a password. Configure READER_PASSWORD before deploying.':'Password protected.'}</p>`;}
async function refresh(){[state.docs,state.vocab]=await Promise.all([api('/api/documents'),api('/api/vocabulary')]);$('#library-count').textContent=state.docs.length;$('#vocab-count').textContent=state.vocab.length;renderLibrary();renderVocabulary();}
async function route(){const hash=location.hash.slice(1)||'library';if(hash.startsWith('read/')){const [,id,page]=hash.split('/');const doc=state.docs.find(d=>d.id===id);if(!doc){toast('Document not found.',true);location.hash='library';return;}await openReader(doc,Number(page)||doc.last_page);return;}setCropMode(false);state.view=hash==='vocabulary'?'vocabulary':'library';state.pageSeq++;document.body.classList.remove('reader-active');$('#reader-view').classList.add('hidden');$('#library-view').classList.toggle('hidden',state.view!=='library');$('#vocabulary-view').classList.toggle('hidden',state.view!=='vocabulary');$$('[data-nav]').forEach(el=>el.classList.toggle('active',el.dataset.nav===state.view));}
window.addEventListener('hashchange',()=>route().catch(e=>toast(e.message,true)));
function renderLibrary(){
 const query=$('#library-search').value.toLowerCase();const docs=state.docs.filter(d=>d.title.toLowerCase().includes(query));
 $('#document-total').textContent=state.docs.length;$('#empty-library').classList.toggle('hidden',state.docs.length>0);$('#document-grid').innerHTML=docs.map(d=>{
 const progress=d.total_pages?Math.round(d.last_page/d.total_pages*100):0;const working=['queued','processing'].includes(d.status);const status=d.status==='queued'?'Waiting for worker…':d.status==='processing'?`Processing ${d.processed_pages} / ${d.total_pages||'?'} pages`:d.status==='error'?'Processing failed':d.status==='warning'?'Ready · some pages need attention':'';
 return `<article class="document-card"><button class="cover-button" data-open="${d.id}" aria-label="Read ${escapeHTML(d.title)}">${d.processed_pages?`<img src="/api/documents/${d.id}/cover" alt="Cover of ${escapeHTML(d.title)}" loading="lazy">`:'<div class="cover-placeholder"><span>阅</span><small>Your story is on its way</small></div>'}${status?`<span class="cover-status">${escapeHTML(status)}</span>`:''}</button><div class="doc-title-row"><h3>${escapeHTML(d.title)}</h3><button class="icon-button" data-rename="${d.id}" aria-label="Rename ${escapeHTML(d.title)}">${icon('edit')}</button><button class="icon-button" data-delete="${d.id}" aria-label="Delete ${escapeHTML(d.title)}">${icon('trash')}</button></div><p class="doc-meta">${d.total_pages?`${d.total_pages} pages · ${d.last_page>1?`Page ${d.last_page}`:'Not started'}`:'Preparing document'}</p><div class="progress"><span style="width:${working?(d.total_pages?d.processed_pages/d.total_pages*100:0):progress}%"></span></div>${d.error?`<div class="doc-error">${escapeHTML(d.error)} <button class="text-button" data-retry="${d.id}">Retry processing</button></div>`:''}</article>`;
 }).join('') || (state.docs.length?'<div class="empty-state">No matching stories.</div>':'');
 const recent=state.docs.filter(d=>d.processed_pages>0&&d.last_page>1).sort((a,b)=>b.updated_at.localeCompare(a.updated_at))[0];
 $('#continue-card').innerHTML=recent?`<div class="continue-card"><img src="/api/documents/${recent.id}/cover" alt=""><div><p class="eyebrow">PICK UP WHERE YOU LEFT OFF</p><h2>${escapeHTML(recent.title)}</h2><p class="muted">Page ${recent.last_page} of ${recent.total_pages}</p></div><button class="primary" data-open="${recent.id}">Continue reading</button></div>`:'';
 $$('[data-open]').forEach(el=>el.onclick=()=>{const doc=state.docs.find(d=>d.id===el.dataset.open);if(!doc.processed_pages){toast('This document is waiting for its first page. Make sure the worker is running.');return;}location.hash=`read/${doc.id}/${doc.last_page}`;});
 $$('[data-rename]').forEach(el=>el.onclick=()=>renameDocument(el.dataset.rename));
 $$('[data-delete]').forEach(el=>el.onclick=()=>deleteDocument(el.dataset.delete));
 $$('[data-retry]').forEach(el=>el.onclick=async()=>{try{await api(`/api/documents/${el.dataset.retry}/retry`,{method:'POST'});await refresh();toast('Queued for processing.');}catch(e){toast(e.message,true);}});
}
$('#library-search').oninput=renderLibrary;
async function confirmDelete(title,message){$('#confirm-title').textContent=title;$('#confirm-text').textContent=message;const dialog=$('#confirm-dialog');dialog.returnValue='cancel';dialog.showModal();return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true}));}
async function deleteDocument(id){const doc=state.docs.find(d=>d.id===id);if(!await confirmDelete('Delete this story?',`“${doc.title}” and its PDF will be removed. Saved vocabulary and its source text will be kept.`))return;try{await api(`/api/documents/${id}`,{method:'DELETE'});await refresh();toast('Document deleted.');}catch(e){toast(e.message,true);}}
function renameDocument(id){const dialog=$('#rename-dialog');$('#rename-title').value=state.docs.find(d=>d.id===id).title;dialog.showModal();$('#rename-form').onsubmit=async e=>{e.preventDefault();try{await api(`/api/documents/${id}`,{method:'PATCH',body:JSON.stringify({title:$('#rename-title').value})});dialog.close();await refresh();}catch(e){toast(e.message,true);}};}
$$('.upload-trigger').forEach(el=>el.onclick=()=>$('#pdf-input').click());
const zone=$('#upload-zone');zone.onclick=()=>$('#pdf-input').click();zone.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();$('#pdf-input').click();}};
['dragenter','dragover'].forEach(name=>zone.addEventListener(name,e=>{e.preventDefault();zone.classList.add('drag');}));['dragleave','drop'].forEach(name=>zone.addEventListener(name,e=>{e.preventDefault();zone.classList.remove('drag');}));zone.addEventListener('drop',e=>uploadFiles(e.dataTransfer.files));
$('#pdf-input').onchange=async e=>{await uploadFiles(e.target.files);e.target.value='';};
async function uploadFiles(files){for(const file of files){if(!file.name.toLowerCase().endsWith('.pdf')){toast(`${file.name}: please choose a PDF.`,true);continue;}if(file.size>100*1024*1024){toast(`${file.name}: maximum size is 100 MB.`,true);continue;}try{toast(`Uploading ${file.name}…`);await new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/documents');xhr.upload.onprogress=e=>{if(e.lengthComputable)toast(`Uploading ${file.name} · ${Math.round(e.loaded/e.total*100)}%`);};xhr.onerror=()=>reject(Error('Upload interrupted. Please try again.'));xhr.onload=()=>{let body;try{body=JSON.parse(xhr.responseText);}catch{};if(xhr.status>=200&&xhr.status<300)resolve(body);else reject(Error(body?.detail||'Upload failed.'));};const form=new FormData();form.append('file',file);xhr.send(form);});toast('Uploaded. Your PDF is queued for processing.');await refresh();}catch(e){toast(e.message,true);}}}
function renderVocabulary(){
 const query=$('#vocab-search').value.toLowerCase();const entries=state.vocab.filter(v=>[v.chinese,v.pinyin,v.definition,v.sentence,v.source_title].join(' ').toLowerCase().includes(query));
 const validIds=new Set(state.vocab.map(v=>v.id));state.selected=new Set([...state.selected].filter(id=>validIds.has(id)));
 $('#vocab-list').innerHTML=entries.length?`<table class="vocab-table"><thead><tr><th><input type="checkbox" id="select-all" aria-label="Select all visible vocabulary" ${entries.every(v=>state.selected.has(v.id))?'checked':''}></th><th>WORD / PINYIN</th><th>MEANING & CONTEXT</th><th>SOURCE</th><th></th></tr></thead><tbody>${entries.map(v=>`<tr><td><input type="checkbox" data-select="${v.id}" aria-label="Select ${escapeHTML(v.chinese)}" ${state.selected.has(v.id)?'checked':''}></td><td><span class="word-hanzi" lang="zh-Hans">${escapeHTML(v.chinese)}</span><span class="word-pinyin">${escapeHTML(v.pinyin)}</span></td><td>${escapeHTML(v.definition)}${v.sentence?`<div class="word-sentence" lang="zh-Hans">${escapeHTML(v.sentence)}</div>`:''}</td><td>${v.document_id?`<button class="source-link" data-source="${v.id}">${escapeHTML(v.source_title)}${v.page?`<br>Page ${v.page}`:''}</button>`:`<span class="source-text">${escapeHTML(v.source_title||'Personal entry')}${v.page?`<br>Page ${v.page}`:''}</span>`}</td><td><div class="row-actions"><button class="icon-button" data-edit-word="${v.id}" aria-label="Edit ${escapeHTML(v.chinese)}">${icon('edit')}</button><button class="icon-button" data-remove-word="${v.id}" aria-label="Remove ${escapeHTML(v.chinese)}">${icon('trash')}</button></div></td></tr>`).join('')}</tbody></table>`:`<div class="empty-state"><span class="lookup-hanzi">记</span><h2>${query?'No matching words.':'Your next discovery belongs here.'}</h2><p>${query?'Try a different character, reading, or meaning.':'Save a word while reading, or add one of your own.'}</p></div>`;
 $('#select-all')?.addEventListener('change',e=>{entries.forEach(v=>e.target.checked?state.selected.add(v.id):state.selected.delete(v.id));renderVocabulary();});
 $$('[data-select]').forEach(el=>el.onchange=()=>{el.checked?state.selected.add(Number(el.dataset.select)):state.selected.delete(Number(el.dataset.select));updateExport();});
 $$('[data-edit-word]').forEach(el=>el.onclick=()=>openEntry(state.vocab.find(v=>v.id===Number(el.dataset.editWord))));
 $$('[data-remove-word]').forEach(el=>el.onclick=async()=>{const id=Number(el.dataset.removeWord);const word=state.vocab.find(v=>v.id===id);if(!await confirmDelete('Remove this word?',`Remove “${word.chinese}” from your vocabulary?`))return;try{await api(`/api/vocabulary/${id}`,{method:'DELETE'});await refresh();toast('Vocabulary removed.');}catch(e){toast(e.message,true);}});
 $$('[data-source]').forEach(el=>el.onclick=()=>{const word=state.vocab.find(v=>v.id===Number(el.dataset.source));location.hash=`read/${word.document_id}/${word.page||1}`;});
 updateExport();
}
function updateExport(){$('#export-selected').disabled=!state.selected.size;$('#export-selected').textContent=`Export selected (${state.selected.size})`;$('#export-all').disabled=!state.vocab.length;}
$('#vocab-search').oninput=renderVocabulary;
$('#export-all').onclick=()=>exportWords(null);$('#export-selected').onclick=()=>exportWords([...state.selected]);
async function exportWords(ids){try{const res=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})});if(!res.ok){const error=await res.json();throw Error(error.detail);}const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download='panel-vocabulary.tsv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);toast('TSV exported. Import it into Anki with the five fields shown below.');}catch(e){toast(e.message,true);}}
function openEntry(entry={}){
 state.entry={...entry};$('#entry-heading').textContent=entry.id?'Edit vocabulary':'Save a word';const form=$('#entry-form');['chinese','pinyin','definition','sentence'].forEach(k=>form.elements[k].value=entry[k]||'');const context=$('#entry-context');const line=state.view==='reader'&&state.region?.text.includes(entry.chinese)?state.region.text:'';context.classList.toggle('hidden',!line||!!entry.id);$('#context-line').textContent=line;$('#use-context').onclick=()=>form.elements.sentence.value=line;$('#entry-source').textContent=entry.source_title?`${entry.source_title}${entry.page?` · Page ${entry.page}`:''}`:'Personal vocabulary entry';$('#entry-error').textContent='';$('#entry-dialog').showModal();
}
$('#new-word').onclick=()=>openEntry();
$('#entry-form').onsubmit=async e=>{e.preventDefault();const button=$('button[type=submit]',e.target);button.disabled=true;const data={...state.entry};delete data.id;delete data.created_at;['chinese','pinyin','definition','sentence'].forEach(k=>data[k]=e.target.elements[k].value);try{await api(state.entry.id?`/api/vocabulary/${state.entry.id}`:'/api/vocabulary',{method:state.entry.id?'PUT':'POST',body:JSON.stringify(data)});$('#entry-dialog').close();await refresh();toast('Saved to your vocabulary.');}catch(e){$('#entry-error').textContent=e.message;}finally{button.disabled=false;}};
$$('.dialog-close').forEach(el=>el.onclick=()=>el.closest('dialog').close());
$('#about-button').onclick=()=>$('#info-dialog').showModal();
async function openReader(doc,page){
 setCropMode(false);
 state.view='reader';state.doc=doc;state.page=Math.max(1,Math.min(page,doc.total_pages||1));state.pinned=false;state.region=null;state.lookupSeq++;clearTimeout(state.hoverTimer);
 document.body.classList.add('reader-active');$('#library-view').classList.add('hidden');$('#vocabulary-view').classList.add('hidden');$('#reader-view').classList.remove('hidden');$('#reader-title').textContent=doc.title;$('#direction').value=doc.direction;updateOCRControls();
 $('#page-number').value=state.page;$('#page-number').max=doc.total_pages;$('#page-total').textContent=`/ ${doc.total_pages}`;$('#page-prev').disabled=state.page<=1;$('#page-next').disabled=state.page>=doc.total_pages;$('#page-loading').textContent='Loading page…';$('#page-loading').classList.remove('hidden');$('#page-stage').classList.add('hidden');$('#lookup-panel').classList.remove('open');
 const seq=++state.pageSeq;
 try{const data=await api(`/api/documents/${doc.id}/pages/${state.page}`);if(seq!==state.pageSeq)return;state.pageData=data;if(data.ocr_job){ocrJobs.set(data.ocr_job,{document_id:doc.id,number:state.page});updateOCRControls();}const image=$('#page-image');image.src=`/api/documents/${doc.id}/pages/${state.page}/image`;image.alt=`${doc.title}, page ${state.page}`;await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('Could not load the page image.'));if(image.complete&&image.naturalWidth)resolve();});if(seq!==state.pageSeq)return;
 $('#page-stage').classList.remove('hidden');$('#page-loading').classList.add('hidden');$('#reader-method').textContent=data.method==='embedded'?'Embedded PDF text · hover or tap to explore':data.method==='ocr'?(data.regions.some(r=>r.alignment==='model')?'OCR · model-aligned characters':'Older OCR · re-read this page for better alignment'):'Page image · manual text lookup';$('#page-warning').textContent=data.warning||'';$('#page-warning').classList.toggle('hidden',!data.warning);renderOverlay();fitPage();$('#artwork-scroll').scrollTo(0,0);
 const updated=await api(`/api/documents/${doc.id}`,{method:'PATCH',body:JSON.stringify({last_page:state.page})});Object.assign(doc,updated);renderLibrary();
 }catch(e){if(seq!==state.pageSeq)return;$('#page-loading').textContent=e.message;$('#reader-method').textContent='Page unavailable';}
}
function fitPage(){if(!state.pageData)return;const area=$('#artwork-scroll');const base=Math.max(180,Math.min(state.pageData.width,area.clientWidth-(innerWidth<760?28:56)));$('#page-stage').style.width=`${Math.round(base*state.zoom)}px`;$('#zoom-reset').textContent=`${Math.round(state.zoom*100)}%`;}
window.addEventListener('resize',()=>{if(state.view==='reader')fitPage();});
$('#zoom-in').onclick=()=>{state.zoom=Math.min(3,state.zoom+.25);fitPage();};$('#zoom-out').onclick=()=>{state.zoom=Math.max(.5,state.zoom-.25);fitPage();};$('#zoom-reset').onclick=()=>{state.zoom=1;fitPage();};
function renderOverlay(){const svg=$('#text-overlay');svg.innerHTML='';state.pageData.regions.forEach((region,r)=>{Array.from(region.text).forEach((char,i)=>{if(!/[\u3400-\u9fff]/u.test(char)||!region.boxes[i])return;const poly=document.createElementNS('http://www.w3.org/2000/svg','polygon');poly.setAttribute('points',region.boxes[i].map(p=>`${p[0]*1000},${p[1]*1000}`).join(' '));poly.setAttribute('tabindex','0');poly.setAttribute('role','button');poly.setAttribute('aria-label',`Look up ${char}`);poly.dataset.region=r;poly.dataset.index=i;poly.addEventListener('pointerenter',e=>{if(e.pointerType==='mouse'&&!state.pinned&&!cropMode){clearTimeout(state.hoverTimer);state.hoverTimer=setTimeout(()=>inspectRegion(r,i,false),180);}});poly.addEventListener('pointerleave',()=>clearTimeout(state.hoverTimer));poly.onclick=()=>{if(!cropMode)inspectRegion(r,i,true);};poly.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();inspectRegion(r,i,true);}};svg.append(poly);});});}
async function inspectRegion(r,index,pin){
 state.region=state.pageData.regions[r];state.regionIndex=r;state.anchor=index;state.pinned=pin;state.selectRange=false;
 $('#lookup-panel').classList.add('open');const region=state.region;
 $('#lookup-content').innerHTML=`<p class="eyebrow">${pin?'SELECTED TEXT':'DICTIONARY'}</p><p class="fine">${region.alignment==='model'?'OCR · character positions estimated by the recognition model. Verify unclear text before saving.':region.approximate?'Older OCR · evenly divided character positions. Use Re-read page to improve alignment.':'Text extracted from the PDF. Click a dictionary match to save it.'}</p><div class="recognized-chars">${Array.from(region.text).map((c,i)=>`<button class="char-chip ${i===index?'selected':''}" data-char="${i}">${escapeHTML(c)}</button>`).join('')}</div><button id="range-toggle" class="text-button">Select a range of characters</button><div id="lookup-matches">Looking up…</div><hr class="lookup-divider"><label>Correct or enter a word<input id="corrected-word" value="${escapeHTML(Array.from(region.text)[index]||'')}" maxlength="100"></label><button id="corrected-lookup" class="secondary">Look up corrected text</button><p class="fine">Recognized line: <span lang="zh-Hans">${escapeHTML(region.text)}</span></p>`;
 $$('[data-char]').forEach(el=>el.onclick=()=>{state.pinned=true;const i=Number(el.dataset.char);if(state.selectRange){const start=Math.min(state.anchor,i),end=Math.max(state.anchor,i);const word=Array.from(region.text).slice(start,end+1).join('');$$('[data-char]').forEach(p=>p.classList.toggle('selected',Number(p.dataset.char)>=start&&Number(p.dataset.char)<=end));$('#corrected-word').value=word;performLookup(word);}else{state.anchor=i;$$('[data-char]').forEach(p=>p.classList.toggle('selected',p===el));$('#corrected-word').value=Array.from(region.text)[i];performLookup(region.text,i);}});
 $('#range-toggle').onclick=()=>{state.pinned=true;state.selectRange=!state.selectRange;$('#range-toggle').textContent=state.selectRange?'Tap the last character in the range':'Select a range of characters';};$('#corrected-lookup').onclick=()=>{state.pinned=true;performLookup($('#corrected-word').value.trim());};
 $$('polygon', $('#text-overlay')).forEach(p=>p.classList.toggle('selected',Number(p.dataset.region)===r&&Number(p.dataset.index)===index));
 await performLookup(region.text,index);
}
async function performLookup(text,index){const seq=++state.lookupSeq;const target=$('#lookup-matches');if(!target)return;target.textContent='Looking up…';try{const params=new URLSearchParams({text});if(index!==undefined)params.set('index',index);const entries=await api(`/api/lookup?${params}`);if(seq!==state.lookupSeq)return;target.innerHTML=entries.length?entries.map((entry,i)=>`<button class="lookup-choice" data-choice="${i}"><span class="choice-word" lang="zh-Hans">${escapeHTML(entry.chinese)}</span><span class="choice-pinyin">${escapeHTML(entry.pinyin)}</span><span class="choice-meaning">${escapeHTML(entry.definition)}</span><span class="choice-save">SAVE TO VOCABULARY</span></button>`).join(''):`<p class="fine">${state.status?.dictionary_entries?'No dictionary match. Correct the recognized text or add the meaning manually.':'The dictionary has not been installed. No definitions are being simulated.'}</p><button id="manual-save" class="secondary">Add vocabulary manually</button>`;
 $$('[data-choice]').forEach(el=>el.onclick=()=>{state.pinned=true;openEntry({...entries[Number(el.dataset.choice)],...readerSource(),sentence:''});});$('#manual-save')?.addEventListener('click',()=>openEntry({chinese:$('#corrected-word')?.value||text,...readerSource()}));}catch(e){if(seq===state.lookupSeq)target.textContent=e.message;}}
function readerSource(){return state.view==='reader'&&state.doc?{document_id:state.doc.id,source_title:state.doc.title,page:state.page}:{};}
function manualLookup(){state.pinned=true;state.region=null;state.lookupSeq++;$('#lookup-panel').classList.add('open');$('#lookup-content').innerHTML='<p class="eyebrow">YOUR OWN DISCOVERY</p><h2>Look up Chinese text</h2><p class="fine">Enter a character or word. You can also correct text that OCR missed.</p><label>Chinese<input id="corrected-word" maxlength="100" placeholder="你好"></label><button id="corrected-lookup" class="primary">Look up word</button><div id="lookup-matches"></div>';$('#corrected-lookup').onclick=()=>performLookup($('#corrected-word').value.trim());$('#corrected-word').onkeydown=e=>{if(e.key==='Enter')performLookup(e.target.value.trim());};$('#corrected-word').focus();}
$('#manual-word').onclick=manualLookup;$('#lookup-manual-empty').onclick=manualLookup;$('#close-lookup').onclick=()=>{state.pinned=false;state.lookupSeq++;$('#lookup-panel').classList.remove('open');$$('polygon.selected').forEach(p=>p.classList.remove('selected'));};
$('#reader-back').onclick=()=>location.hash='library';
function turnPage(delta){if(state.doc){const page=Math.max(1,Math.min(state.doc.total_pages,state.page+delta));if(page!==state.page)location.hash=`read/${state.doc.id}/${page}`;}}
$('#page-prev').onclick=()=>turnPage(-1);$('#page-next').onclick=()=>turnPage(1);$('#page-number').onchange=e=>{const page=Number(e.target.value);if(Number.isInteger(page)&&page>=1&&page<=state.doc.total_pages)location.hash=`read/${state.doc.id}/${page}`;else e.target.value=state.page;};
$('#direction').onchange=async e=>{try{const doc=await api(`/api/documents/${state.doc.id}`,{method:'PATCH',body:JSON.stringify({direction:e.target.value})});Object.assign(state.doc,doc);}catch(e){toast(e.message,true);}};
window.addEventListener('keydown',e=>{if(state.view!=='reader'||e.target.closest('input,textarea,select,dialog')||$$('dialog[open]').length)return;const rtl=state.doc.direction==='rtl';if(e.key==='ArrowRight'){e.preventDefault();turnPage(rtl?-1:1);}if(e.key==='ArrowLeft'){e.preventDefault();turnPage(rtl?1:-1);}if(e.key==='Escape'){setCropMode(false);$('#close-lookup').click();}});
setInterval(async()=>{if(document.hidden||$('#app').classList.contains('hidden'))return;if(state.docs.some(d=>['queued','processing'].includes(d.status))){try{const before=state.docs.some(d=>d.status==='processing');await refresh();if(before&&!state.docs.some(d=>['queued','processing'].includes(d.status)))toast('PDF processing finished.');}catch(e){console.warn(e.message);}}},2500);
function updateOCRControls(){
 const busy=[...ocrJobs.values()].some(j=>j.document_id===state.doc?.id&&j.number===state.page);
 $('#reread-page').disabled=busy;$('#select-area').disabled=busy;
 $('#reread-page').textContent=busy?'Re-reading…':'Re-read page';
}
function setCropMode(enabled){
 cropMode=enabled;cropStart=null;cropArea=null;
 $('#text-overlay')?.classList.toggle('selecting-area',enabled);
 $('#crop-surface')?.remove();$('#crop-outline')?.remove();
 $('#select-area').textContent=enabled?'Cancel selection':'Re-read area';
 if(!enabled)return;
 state.pinned=true;clearTimeout(state.hoverTimer);$('#lookup-panel').classList.remove('open');
 const surface=document.createElementNS('http://www.w3.org/2000/svg','rect');
 surface.id='crop-surface';surface.setAttribute('width','1000');surface.setAttribute('height','1000');surface.setAttribute('fill','transparent');surface.setAttribute('pointer-events','all');$('#text-overlay').append(surface);
 toast('Drag a box around a complete line or speech bubble. Escape cancels.');
}
$('#select-area').onclick=()=>setCropMode(!cropMode);
$('#reread-page').onclick=()=>requestReread(null);
function pagePoint(event){const b=$('#text-overlay').getBoundingClientRect();return [Math.max(0,Math.min(1,(event.clientX-b.left)/b.width)),Math.max(0,Math.min(1,(event.clientY-b.top)/b.height))];}
$('#text-overlay').addEventListener('pointerdown',e=>{
 if(!cropMode||e.button!==0)return;e.preventDefault();e.stopPropagation();
 cropStart=pagePoint(e);$('#text-overlay').setPointerCapture(e.pointerId);
 const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');rect.id='crop-outline';$('#text-overlay').append(rect);
},true);
$('#text-overlay').addEventListener('pointermove',e=>{
 if(!cropMode||!cropStart)return;const p=pagePoint(e);cropArea=[Math.min(p[0],cropStart[0]),Math.min(p[1],cropStart[1]),Math.max(p[0],cropStart[0]),Math.max(p[1],cropStart[1])];
 const r=$('#crop-outline');r.setAttribute('x',cropArea[0]*1000);r.setAttribute('y',cropArea[1]*1000);r.setAttribute('width',(cropArea[2]-cropArea[0])*1000);r.setAttribute('height',(cropArea[3]-cropArea[1])*1000);
});
$('#text-overlay').addEventListener('pointerup',e=>{
 if(!cropMode||!cropStart)return;e.preventDefault();e.stopPropagation();
 const area=cropArea;setCropMode(false);
 if(area&&area[2]-area[0]>=.005&&area[3]-area[1]>=.005)requestReread(area);else toast('Drag a larger box around the text.',true);
},true);
$('#text-overlay').addEventListener('pointercancel',()=>setCropMode(false));
async function requestReread(area){
 const docId=state.doc.id,number=state.page;
 try{const job=await api(`/api/documents/${docId}/pages/${number}/ocr`,{method:'POST',body:JSON.stringify({area})});ocrJobs.set(job.id,{document_id:docId,number});updateOCRControls();toast('Queued to re-read. Existing text stays available until recognition succeeds.');}catch(e){toast(e.message,true);}
}
setInterval(async()=>{
 if(pollingOCR||!ocrJobs.size||$('#app').classList.contains('hidden'))return;pollingOCR=true;
 try{for(const [id,source] of ocrJobs){const job=await api(`/api/ocr-jobs/${id}`);if(job.status==='done'||job.status==='error'){
 ocrJobs.delete(id);updateOCRControls();
 if(job.status==='error')toast(job.error||'Recognition failed; previous text was kept.',true);
 else{toast('Text recognition updated.');if(state.view==='reader'&&state.doc.id===source.document_id&&state.page===source.number)await openReader(state.doc,state.page);}
 }}}catch(e){console.warn(e.message);}finally{pollingOCR=false;}
},1500);

boot();
