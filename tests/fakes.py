"""In-memory TMS fake for offline, reproducible testing; not used in production."""
class FakeTMS:
    def __init__(self):
        self.ndrs={}
        self.writes=[]
        self.idempotency={}
    def close(self): pass
    def ndr(self,awb): return self.ndrs[awb]
    def shipment(self,awb): return {"status":"NDR","opted_out":False}
    def serviceable(self,pin): return len(pin)==6 and pin.isascii() and pin.isdigit() and pin[0]!="0" and pin not in {"999999","123456"}
    def write(self,awb,action,payload,idem):
        if idem not in self.idempotency:
            self.idempotency[idem]=(awb,action,payload)
            self.writes.append({"awb":awb,"action":action,**payload})
        return {"ok":True}
    def add(self,awb,reason,lang="en",city="Mumbai",brand="Pilot Brand"):
        n={"awb":awb,"ndr_id":"NDR-"+awb,"reason_code":reason,"brand":brand,
           "customer":{"preferred_language":lang},"address":{"city":city},"payment_mode":"COD"}
        self.ndrs[awb]=n
        return n
