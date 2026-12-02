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


// Keep the component height aligned with the visible page after navigation and data updates.
let resizeFrame;
const resize = () => {
  cancelAnimationFrame(resizeFrame);
  resizeFrame = requestAnimationFrame(() => {
    const height = Math.max(800, document.documentElement.scrollHeight, document.body.scrollHeight);
    parent.postMessage({isStreamlitMessage:true,type:'streamlit:setFrameHeight',height},'*');
  });
};
new ResizeObserver(resize).observe(document.body);
addEventListener('hashchange',resize);
resize();
