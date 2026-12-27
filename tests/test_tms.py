import httpx
from app.tms import TMSClient
class NoWait:
    def acquire(self,key): pass

def test_5xx_retry_idempotency_and_pagination():
    calls=[];mutations=set()
    def handler(request):
        if request.method=="POST":
            token=request.headers["Idempotency-Key"]
            calls.append(token);mutations.add(token)
            if len(calls)==1: return httpx.Response(500,json={"error":"lost response"})
            return httpx.Response(200,json={"ok":True})
        page=request.url.params.get("page")
        return httpx.Response(200,json={"data":[{"awb":page}],"next_page":2 if page=="1" else None})
    c=TMSClient("fake",transport=httpx.MockTransport(handler),sleep=lambda _:None,rate_limiter=NoWait())
    assert list(c.iter_ndrs())==[{"awb":"1"},{"awb":"2"}]
    c.write("AWB","reattempt",{"date":"2026-12-28","slot":"morning"},"same-key")
    assert calls==["same-key","same-key"] and len(mutations)==1
    c.close()

def test_rate_limit_retry_after():
    waits=[];calls=[]
    def handler(request):
        calls.append(request)
        if len(calls)==1: return httpx.Response(429,headers={"Retry-After":"3"})
        return httpx.Response(200,json={"valid":True,"serviceable":True})
    c=TMSClient("fake",transport=httpx.MockTransport(handler),sleep=waits.append,rate_limiter=NoWait())
    assert c.serviceable("560038")
    assert waits==[3.0]
    c.close()
