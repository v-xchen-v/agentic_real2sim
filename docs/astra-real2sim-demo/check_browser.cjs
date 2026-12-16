const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE||'playwright');
const path=require('path');const {pathToFileURL}=require('url');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH||'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 const errors=[],bad=[];const results={};
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  page.on('pageerror',e=>errors.push(String(e)));page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('favicon.ico'))bad.push(r.url())});
  const origin='http://127.0.0.1:8776/';await page.goto(origin,{waitUntil:'networkidle'});
  await page.waitForFunction(()=>document.querySelector('#demo').readyState>=1&&!document.querySelector('#camera').disabled);
  if(await page.locator('.stage').count()!==6)throw Error('Missing stages');
  if((await page.locator('video').boundingBox()).y>(await page.locator('#flow-title').boundingBox()).y)throw Error('Video must come before process');
  await page.locator('[data-time="16"]').click();
  await page.waitForFunction(()=>{const v=document.querySelector('#demo');return v.currentTime>16&&v.currentTime<18&&v.playbackRate===.25});
  await page.locator('video').evaluate(v=>v.pause());const t=await page.locator('video').evaluate(v=>v.currentTime);
  await page.locator('#camera').selectOption('ext2');await page.waitForFunction(()=>!document.querySelector('#camera').disabled&&document.querySelector('#status').textContent.includes('视角 2'));
  results.camera_switch_time_error_s=await page.locator('video').evaluate((v,t)=>Math.abs(v.currentTime-t),t);
  if(results.camera_switch_time_error_s>.05)throw Error('Camera switch lost time');
  results.video_shape=await page.locator('video').evaluate(v=>[v.videoWidth,v.videoHeight,v.duration]);
  if(results.video_shape[0]!==1280||results.video_shape[1]!==408)throw Error('Not final two-panel video');
  for(const image of await page.locator('img:not(.print-only)').all()){
   await image.scrollIntoViewIfNeeded();await image.evaluate(e=>e.decode());
  }
  for(const a of await page.locator('a').all()){
   const href=await a.getAttribute('href');if(href&&!href.startsWith('http')&&!(await page.request.get(new URL(href,origin).href)).ok())throw Error('Broken local link '+href);
  }
  await page.locator('[data-time="7"]').click();await page.waitForFunction(()=>document.querySelector('#demo').currentTime>7.05);await page.locator('video').evaluate(v=>v.pause());
  await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:'/tmp/astra-demo-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error('Mobile horizontal overflow');
  await page.screenshot({path:'/tmp/astra-demo-mobile.png',fullPage:true});results.mobile_no_horizontal_overflow=true;
  // Verify a self-contained offline package, including seeking under file://.
  const offline=await browser.newPage();offline.on('pageerror',e=>errors.push(String(e)));
  const file=process.env.ASTRA_DEMO_OFFLINE||path.join(__dirname,'index.html');
  await offline.goto(pathToFileURL(file).href,{waitUntil:'load'});
  await offline.waitForFunction(()=>document.querySelector('#demo').readyState>=1&&!document.querySelector('#camera').disabled);
  await offline.locator('[data-time="16"]').click();await offline.waitForFunction(()=>document.querySelector('#demo').currentTime>16&&document.querySelector('#demo').playbackRate===.25);
  await offline.locator('#camera').selectOption('ext2');await offline.waitForFunction(()=>!document.querySelector('#camera').disabled&&document.querySelector('#status').textContent.includes('视角 2'));
  results.offline_playback_and_camera_switch=true;results.six_stages=true;results.video_first=true;results.release_slow_motion=true;
  if(errors.length||bad.length)throw Error(JSON.stringify({errors,bad}));
  console.log(JSON.stringify({...results,errors,missing:bad},null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
