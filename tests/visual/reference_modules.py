"""Serve exactly the same synthetic HTTPS module documents without any upstream network."""
from module_cases import SITE, POLICY, cases


async def run(browser):
    result={}
    for name,html,files,expected in cases():
        page=await browser.new_page(service_workers="block")
        requests=[]
        async def route(request):
            url=request.request.url
            if url==SITE:
                await request.fulfill(content_type="text/html; charset=utf-8",body=html,
                                      headers={"Content-Security-Policy":POLICY})
                return
            path=url[len(SITE)-1:] if url.startswith(SITE) else ""
            if path in files:
                requests.append(path)
                await request.fulfill(content_type="text/javascript",body=files[path])
            else:
                await request.abort()
        try:
            await page.route("**/*",route)
            await page.goto(SITE,wait_until="load",timeout=6000)
            title=await page.title()
            result[name]=dict(title=title,expected=expected,matched=title==expected,requests=sorted(requests))
        except Exception as exc:
            result[name]=dict(error=type(exc).__name__,expected=expected,matched=False)
        finally:
            await page.close()
    return result
