const pending = new Map();
let sequence = 0, ready = false;
const queue = [];
function sendNext() {
  if (!ready || !queue.length) return;
  ready = false;
  parent.postMessage({isStreamlitMessage:true,type:'streamlit:setComponentValue',value:queue[0]},'*');
}
addEventListener('message', event => {
  if(event.source!==parent || event.data.type!=='streamlit:render') return;
  const response=event.data.args.response;
  if(response && pending.has(response.id)){
    pending.get(response.id)(new Response(JSON.stringify(response.body),{status:response.status}));
    pending.delete(response.id);
    queue.shift();
  }
  ready=true;
  sendNext();
});
const originalFetch=window.fetch;
window.fetch=(url,options={})=>{
  if(!String(url).startsWith('/api/')) return originalFetch(url,options);
  return new Promise(resolve=>{
    const request={id:crypto.randomUUID(),path:String(url).slice(5),body:options.body?JSON.parse(options.body):null};
    pending.set(request.id,resolve);queue.push(request);sendNext();
  });
};
addEventListener('click',event=>{
  const a=event.target.closest('a');
  if(!a)return;
  const href=a.getAttribute('href');
  if(href==='/' || href.startsWith('/dashboard.html')){
    event.preventDefault();
    location.href=href==='/'?'index.html':href.replace('/dashboard.html','dashboard.html');
  }
});
parent.postMessage({isStreamlitMessage:true,type:'streamlit:componentReady',apiVersion:1},'*');
parent.postMessage({isStreamlitMessage:true,type:'streamlit:setFrameHeight',height:window.innerHeight||900},'*');


// Scroll inside the application frame so fixed navigation and viewport units remain stable.
addEventListener('DOMContentLoaded', () => {
  if (window.frameElement) window.frameElement.setAttribute('scrolling', 'yes');
  const style = document.createElement('style');
  style.textContent = 'html{height:100%;overflow-y:auto!important;overflow-x:hidden}body{min-height:100%;overflow:visible!important}';
  document.head.appendChild(style);
});
parent.postMessage({isStreamlitMessage:true,type:'streamlit:setFrameHeight',height:900},'*');
