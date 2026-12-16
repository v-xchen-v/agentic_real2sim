const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE || 'playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH||'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:1600,height:1100}});const errors=[],missing=[];
  page.on('pageerror',e=>errors.push(String(e)));page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('favicon.ico'))missing.push(r.url())});
  const origin=process.env.CP2_REVIEW_URL||'http://127.0.0.1:8775/';
  await page.goto(origin,{waitUntil:'networkidle'});
  const get=async path=>{const r=await page.request.get(new URL(path,origin).href);if(!r.ok())throw Error('Missing '+path);return await r.json()};
  const selected=await get('selected_alignment.json'),report=await get('alignment_report.json'),validation=await get('validation.json'),render=await get('render.json'),pack=await get('alignment_package.json');
  if(selected.candidate_id!=='c008'||[report.selected_candidate,validation.selected_candidate,render.selected_candidate,pack.selected_candidate].some(x=>x!=='c008'))throw Error('Selection metadata disagree');
  if(validation.status!=='not_evaluated'||validation.summary!==null)throw Error('Historical validation misattributed');
  if(await page.locator('#selected-candidate').textContent()!=='c008')throw Error('Wrong canonical result');
  await page.waitForFunction(()=>[...document.querySelectorAll('video')].length===2&&[...document.querySelectorAll('video')].every(v=>v.readyState>=1));
  const shapes=await page.locator('video').evaluateAll(vs=>vs.map(v=>[v.videoWidth,v.videoHeight,v.duration]));
  for(const [w,h,d] of shapes)if(w!==1920||h!==424||Math.abs(d-616/30)>.05)throw Error('Bad video geometry/duration');
  await page.locator('#grasp').click();await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.currentTime>7.05));
  await page.locator('#entry').click();await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.currentTime>16&&v.currentTime<18&&v.playbackRate===.25));
  await page.locator('#pause').click();if(!(await page.locator('video').evaluateAll(vs=>vs.every(v=>v.paused))))throw Error('Pause failed');
  await page.locator('#settled').click();await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.currentTime===19&&v.paused));
  await page.locator('#normal').click();if(!(await page.locator('video').evaluateAll(vs=>vs.every(v=>v.playbackRate===1))))throw Error('Speed failed');
  for(const a of await page.locator('a').all()){
    const href=await a.getAttribute('href');if(href&&!(await page.request.get(new URL(href,page.url()).href)).ok())throw Error('Missing link '+href);
  }
  await page.screenshot({path:'/tmp/cp2-m9-selected-c008-browser.png',fullPage:true});
  await page.goto(new URL('selection_v1/index.html#entry',origin).href,{waitUntil:'networkidle'});
  if(!(await page.locator('h1').textContent()).includes('c009'))throw Error('Historical page lost');
  await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.readyState>=1&&v.currentTime===16&&v.playbackRate===.25));
  if((await get('selection_v1/validation.json')).selected_candidate!=='c009')throw Error('Historical validation lost');
  await page.goto(new URL('task_example/index.html#entry',origin).href,{waitUntil:'networkidle'});
  await page.waitForURL('**/index.html#entry');
  if(await page.locator('#selected-candidate').textContent()!=='c008')throw Error('Old bookmark did not resolve to canonical c008');
  if(errors.length||missing.length)throw Error(JSON.stringify({errors,missing}));
  console.log(JSON.stringify({selected_candidate:'c008',historical_candidate:'c009',video_shapes:shapes,release_slow_motion:true,legacy_link_redirect:true,validation_candidate_binding:true,errors,missing},null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
