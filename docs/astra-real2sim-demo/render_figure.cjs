const {chromium}=require(process.env.CP2_PLAYWRIGHT_MODULE||'playwright');
const path=require('path');const {pathToFileURL}=require('url');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CP2_CHROME_PATH||'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:1920,height:1320},deviceScaleFactor:1});
  await page.goto(pathToFileURL(path.join(__dirname,'assets/pipeline.svg')).href,{waitUntil:'networkidle'});
  await page.evaluate(()=>document.fonts.ready);
  const overflow=await page.locator('text').evaluateAll(nodes=>nodes.map(e=>({text:e.textContent,b:e.getBBox()})).filter(x=>x.b.x<0||x.b.y<0||x.b.x+x.b.width>1920||x.b.y+x.b.height>1320).map(x=>x.text));
  if(overflow.length)throw Error('Figure overflow: '+JSON.stringify(overflow));
  await page.screenshot({path:path.join(__dirname,'assets/pipeline.png'),fullPage:true});
  console.log('Exported pipeline.png; all '+await page.locator('text').count()+' text elements fit the figure.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
