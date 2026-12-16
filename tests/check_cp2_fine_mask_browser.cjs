// Native-frame mask review: camera/frame/layer controls and complete local image availability.
const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE || 'playwright');
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH || '/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
try {
const page=await browser.newPage({viewport:{width:1600,height:1100}});page.setDefaultTimeout(15000);
const errors=[],failures=[];page.on('pageerror',e=>errors.push(String(e)));page.on('response',r=>{if(r.status()>=400&&!r.url().endsWith('favicon.ico'))failures.push([r.status(),r.url()]);});
await page.goto(process.env.CP2_MASK_URL || 'http://127.0.0.1:8773/mask_comparison.html',{waitUntil:'networkidle'});
const frames=await page.locator('#frame option').evaluateAll(nodes=>nodes.map(n=>n.value));
if(frames.length!==8)throw Error('Missing selected frames');
let checks=0;
for(const role of ['ext1','ext2']){
 await page.locator('#camera').selectOption(role);
 for(const frame of frames){
  await page.locator('#frame').selectOption(frame);
  for(const layer of ['exclusion','tight','shadows','difference']){
   await page.locator('#layer').selectOption(layer);
   for(const id of ['source','old','fine'])await page.locator('#'+id).evaluate(e=>e.decode());
   const dims=await page.locator('#fine').evaluate(e=>[e.naturalWidth,e.naturalHeight]);if(dims[0]!==1280||dims[1]!==720)throw Error('Lost native detail');checks++;
  }
 }
 for(const mode of ['audit','filled']){
  await page.locator('#background').selectOption(mode);
  for(const id of ['oldBackground','newBackground'])await page.locator('#'+id).evaluate(e=>e.decode());
 }
}
await page.locator('#frame').selectOption('0');await page.locator('#layer').selectOption('exclusion');
await page.locator('#fine').evaluate(e=>e.decode());await page.screenshot({path:process.env.CP2_BROWSER_SCREENSHOT || '/tmp/cp2-m7-fine-masks.png',fullPage:true});
if(errors.length||failures.length)throw Error(JSON.stringify({errors,failures}));console.log(JSON.stringify({mask_variants_checked:checks,errors,failures},null,2));
} finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
