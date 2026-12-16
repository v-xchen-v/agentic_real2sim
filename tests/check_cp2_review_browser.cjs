// Optional browser regression for the bundled DROID CP2-M6 sample. Requires Playwright and Chrome.
const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE || 'playwright');
let debugPage,debugBrowser;
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH || '/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
debugBrowser=browser;const page=await browser.newPage({viewport:{width:1440,height:1100}});debugPage=page;page.setDefaultTimeout(8000);const errors=[];const failures=[];
page.on('pageerror',e=>errors.push(String(e)));page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('favicon.ico'))failures.push([r.status(),r.url()]);});
await page.goto(process.env.CP2_REVIEW_URL || 'http://127.0.0.1:8770/',{waitUntil:'networkidle'});
await page.waitForFunction(()=>window.reviewController&&document.querySelector('video').readyState>=2);
const get=()=>page.evaluate(()=>({frame:reviewController.getFrame(),role:reviewController.getRole(),paused:document.querySelector('video').paused,time:document.querySelector('video').currentTime,
 width:document.querySelector('video').videoWidth,height:document.querySelector('video').videoHeight,duration:document.querySelector('video').duration,label:document.getElementById('pairLabel').textContent}));
const initial=await get();if(initial.width!==1280||initial.height!==424)throw Error('wrong video dimensions');
await page.locator('[data-event="tip"]').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===250);const tip=await get();
await page.locator('#next').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===251);
await page.locator('#prev').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===250);
await page.locator('#camera').selectOption('ext2');await page.waitForFunction(()=>reviewController.getRole()==='ext2'&&reviewController.getDecodedFrame()===250&&document.querySelector('video').readyState>=2);
const switched=await get();
await page.locator('#zoom').selectOption('2');if(await page.locator('video').evaluate(e=>e.style.width)!=='200%')throw Error('zoom failed');
await page.locator('#zoom').selectOption('1');await page.locator('#speed').selectOption('0.5');
await page.locator('#play').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()>252);await page.locator('#play').click();const played=await get();if(!played.paused)throw Error('pause failed');
await page.locator('[data-event="final"]').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===615);const end=await get();if(!end.label.includes('无真实画面'))throw Error('missing real tail was fabricated');
await page.locator('[data-event="initial"]').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===0);const ext2Start=await get();if(!ext2Start.label.includes('无真实画面'))throw Error('ext2 initial frame extrapolated');
await page.locator('[data-event="tip"]').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===250);
await page.screenshot({path:process.env.CP2_BROWSER_SCREENSHOT || '/tmp/cp2-m6-browser.png',fullPage:true});
if(errors.length||failures.length)throw Error(JSON.stringify({errors,failures}));
console.log(JSON.stringify({initial,tip,switched,played,end,ext2Start,errors,failures,checks:['video_decode','step_forward_backward','same_frame_camera_switch','zoom','speed_play_pause','event_seek','missing_real_start_and_tail','no_page_errors']},null,2));
await browser.close();
})().catch(async e=>{if(debugPage)console.error('STATE',await debugPage.evaluate(()=>({frame:reviewController.getFrame(),decoded:reviewController.getDecodedFrame(),role:reviewController.getRole(),t:document.querySelector('video').currentTime,seeking:document.querySelector('video').seeking,ready:document.querySelector('video').readyState,paused:document.querySelector('video').paused,src:document.querySelector('video').currentSrc,expectedSeek,loading,pending})));console.error(e);if(debugBrowser)await debugBrowser.close();process.exit(1)});
