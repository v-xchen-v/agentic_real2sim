// M7-specific mode switching and evidence links. Run alongside check_cp2_review_browser.cjs.
const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE || 'playwright');
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH || '/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
try {
const page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(15000);
const errors=[];const failures=[];
page.on('pageerror',e=>errors.push(String(e)));page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('favicon.ico'))failures.push([r.status(),r.url()]);});
await page.goto(process.env.CP2_REVIEW_URL || 'http://127.0.0.1:8772/',{waitUntil:'networkidle'});
await page.waitForFunction(()=>window.reviewController&&reviewController.getDecodedFrame()===0);
await page.locator('[data-event="tip"]').click();await page.waitForFunction(()=>reviewController.getDecodedFrame()===250);
const checks=[];
for(const role of ['ext1','ext2']){
  await page.locator('#camera').selectOption(role);
  await page.waitForFunction(r=>reviewController.getRole()===r&&reviewController.getDecodedFrame()===250,role);
  for(const mode of ['audit','foreground','filled','audit']){
    await page.locator('#backgroundMode').selectOption(mode);
    await page.waitForFunction(m=>reviewController.getMode()===m&&reviewController.getDecodedFrame()===250&&document.querySelector('video').readyState>=2,mode);
    const state=await page.evaluate(()=>({mode:reviewController.getMode(),camera:reviewController.getRole(),frame:reviewController.getDecodedFrame(),time:document.querySelector('video').currentTime,paused:document.querySelector('video').paused,width:document.querySelector('video').videoWidth}));
    if(!state.paused||state.width!==1280||Math.abs(state.time-250/30)>.05)throw Error('Mode/camera state lost: '+JSON.stringify(state));checks.push(state);
  }
}
for(const img of await page.locator('img').all()){
  await img.scrollIntoViewIfNeeded();await img.evaluate(e=>e.decode());
}
for(const path of ['background_report.json','background_package.json','physics_invariants.json','README.md']){
 const response=await page.request.get(new URL(path,page.url()).href);if(!response.ok())throw Error('Missing evidence '+path);
}
await page.locator('#backgroundMode').selectOption('filled');await page.waitForFunction(()=>reviewController.getDecodedFrame()===250);
await page.locator('video').scrollIntoViewIfNeeded();await page.screenshot({path:process.env.CP2_BROWSER_SCREENSHOT || '/tmp/cp2-m7-browser.png'});
if(errors.length||failures.length)throw Error(JSON.stringify({errors,failures}));
console.log(JSON.stringify({checks,images:await page.locator('img').count(),errors,failures},null,2));
} finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
