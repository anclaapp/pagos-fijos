// Lector de texto que funciona dentro de la app, sin internet (Tesseract, licencia Apache 2.0).
let M=null,api=null;
async function ready(){
  if(api)return;
  importScripts('tesseract-core-lstm.wasm.js');
  M=await TesseractCore();
  for(const l of ['eng','spa']){const r=await fetch(l+'.traineddata');if(!r.ok)throw new Error('lang');M.FS.writeFile('/'+l+'.traineddata',new Uint8Array(await r.arrayBuffer()))}
  api=new M.TessBaseAPI();
  if(api.Init('/','eng+spa')===-1)throw new Error('init');
}
onmessage=async e=>{
  try{await ready();M.FS.writeFile('/input',new Uint8Array(e.data));
    if(api.SetImageFile(1,0)===1)throw new Error('img');
    api.Recognize(null);const t=api.GetUTF8Text();postMessage({ok:true,text:t})}
  catch(err){postMessage({ok:false,error:String(err&&err.message||err)})}
};
