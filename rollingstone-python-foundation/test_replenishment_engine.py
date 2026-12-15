import unittest, asyncio, copy
from datetime import date
from types import SimpleNamespace
from replenishment_engine import assess,round_order
from alex_replenishment import Reader, gather

def fixture():
    key={'warehouseCode':'DC-ATL','productSku':'SKU-10003'}
    candidate={**key,'availableQty':40,'targetStockQty':420,'reorderPointQty':160,'safetyStockQty':80,'grossReplenishmentQty':380}
    policy={**key,'enabled':True,'targetStockQty':420,'reorderPointQty':160,'safetyStockQty':80,'orderMultiple':10,'planningLeadDays':5}
    availability={**key,'availableQty':40,'uom':'EA'}
    pos=[{**key,'poNumber':po,'lineNumber':1,'supplierCode':sup,'outstandingQty':n,'orderedQty':n,'receivedQty':0,'deliveryStatus':status,'expectedDeliveryDate':dt} for po,sup,n,status,dt in [('PO-1','S1',14,'OVERDUE','2026-11-26'),('PO-2','S2',24,'EXPECTED','2026-12-17')]]
    inbound=[{**key,'shipmentNumber':'SHIP-2','poNumber':'PO-2','poLineNumber':1,'supplierCode':'S2','status':'IN_TRANSIT','outstandingQty':24,'expectedArrival':'2026-12-17'}]
    disc=[{**key,'poNumber':'PO-1'}]
    suppliers=[{'supplierCode':'S2','status':'ACTIVE','qualificationStatus':'QUALIFIED','riskLevel':'LOW'}]
    lines=[{**p,'status':'ISSUED','uom':'EA','unitPrice':'2.55'} for p in pos]
    orders=[{'poNumber':p['poNumber'],'warehouseCode':'DC-ATL','supplierCode':p['supplierCode'],'status':'ISSUED','currency':'USD','orderDate':'2026-12-01'} for p in pos]
    budgets=[{'warehouseCode':'DC-ATL','currency':'USD','status':'OPEN','budgetCode':'B1','periodStart':'2026-12-01','periodEnd':'2026-12-31','availableAmount':'1000'}]
    return [candidate,policy,availability,pos,inbound,disc,suppliers,lines,orders,budgets,[]]

class EngineTests(unittest.TestCase):
    def run_case(self,f=None,**kwargs): return assess(*(fixture() if f is None else f),as_of=date(2026,12,15),**kwargs)
    def test_reconciliation(self):
        r=self.run_case(); self.assertEqual((r['openPoQty'],r['conservativeSupplyQty'],r['optimisticNetQty'],r['conservativeNetQty'],r['conservativeRoundedQty']),(38,24,342,356,360)); self.assertEqual(r['authorization'],'NOT_AUTHORIZED'); self.assertEqual(r['supplierPriceReferences'][0]['estimatedAmount'],'918.00')
    def test_duplicate_po(self):
        f=fixture(); f[3].append(f[3][0]); self.assertRaises(ValueError,self.run_case,f)
    def test_duplicate_shipment(self):
        f=fixture(); f[4].append(f[4][0]); self.assertRaises(ValueError,self.run_case,f)
    def test_overreported_shipment(self):
        f=fixture(); f[4][0]['outstandingQty']=25; r=self.run_case(f); self.assertEqual(r['conservativeSupplyQty'],0); self.assertIn('SHIPMENT_EXCEEDS_PO',r['flags'])
    def test_unmatched(self):
        f=fixture(); f[4][0]['poNumber']='OTHER'; r=self.run_case(f); self.assertEqual(r['conservativeSupplyQty'],0); self.assertIn('UNMATCHED_INBOUND',r['flags'])
    def test_late(self):
        f=fixture(); f[4][0]['expectedArrival']='2026-12-21'; self.assertEqual(self.run_case(f)['conservativeSupplyQty'],0)
    def test_discrepancy(self):
        f=fixture(); f[5][0]['poNumber']='PO-2'; self.assertEqual(self.run_case(f)['conservativeSupplyQty'],0)
    def test_supplier_risk(self):
        f=fixture(); f[6][0]['riskLevel']='HIGH'; self.assertEqual(self.run_case(f)['supplierPriceReferences'],[])
    def test_currency(self):
        f=fixture(); f[8][1]['currency']='EUR'; self.assertEqual(self.run_case(f)['budgetStatus'],'UNKNOWN')
    def test_budget_shortfall(self):
        f=fixture(); f[9][0]['availableAmount']='900'; self.assertEqual(self.run_case(f)['budgetStatus'],'ESTIMATED_INSUFFICIENT')
    def test_budget_ambiguous(self):
        f=fixture(); f[9].append({**f[9][0],'budgetCode':'B2'}); self.assertEqual(self.run_case(f)['budgetStatus'],'UNKNOWN')
    def test_pending(self):
        f=fixture(); f[10].append({'warehouseCode':'DC-ATL','productSku':'SKU-10003','status':'SUBMITTED'}); self.assertIn('PENDING_PROCUREMENT_EXISTS',self.run_case(f)['flags'])
    def test_inventory_changed(self):
        f=fixture(); f[2]['availableQty']=41; self.assertRaises(ValueError,self.run_case,f)
    def test_supplier_incomplete(self): self.assertEqual(self.run_case(supplier_complete=False)['budgetStatus'],'UNKNOWN')
    def test_round_after_net(self): self.assertEqual(round_order(356,10),360)
    def test_no_negative(self): self.assertEqual(round_order(-5,10),0)
    def test_cross_sku(self):
        f=fixture(); f[3][0]['productSku']='OTHER'; self.assertRaises(ValueError,self.run_case,f)

class Session:
    def __init__(self, pages): self.pages=iter(pages)
    async def call_tool(self, tool, arguments): return SimpleNamespace(isError=False,structuredContent={'result':{'success':True,'data':next(self.pages)}})

def page(p,n,rows): return {'page':p,'size':100,'totalElements':n,'totalPages':(n+99)//100,'items':rows}
class ReaderTests(unittest.TestCase):
    def test_pages(self):
        r=Reader({'inventory':Session([page(0,101,list(range(100))),page(1,101,[100])])}); self.assertEqual(len(asyncio.run(r.pages('inventory','test'))),101)
    def test_partial(self):
        r=Reader({'inventory':Session([page(0,2,[1])])}); self.assertRaises(RuntimeError,asyncio.run,r.pages('inventory','test'))
    def test_changed(self):
        r=Reader({'inventory':Session([page(0,101,list(range(100))),page(1,102,[100,101])])}); self.assertRaises(RuntimeError,asyncio.run,r.pages('inventory','test'))
    def test_empty(self):
        r=Reader({'inventory':Session([page(0,0,[])])}); self.assertEqual(asyncio.run(r.pages('inventory','test')),[])

class GatherTests(unittest.TestCase):
    def test_four_domain_contract(self):
        f=fixture()
        data={'inventory':[page(0,1,[f[0]]),page(0,1,[f[1]]),page(0,1,[f[2]])],
              'procurement':[page(0,len(f[3]),f[3]),page(0,len(f[7]),f[7]),page(0,len(f[8]),f[8]),page(0,len(f[9]),f[9]),page(0,0,[])],
              'receiving':[page(0,len(f[4]),f[4]),page(0,len(f[5]),f[5])],
              'supplier':[page(0,len(f[6]),f[6])]}
        reader=Reader({domain:Session(pages) for domain,pages in data.items()})
        r=asyncio.run(gather(reader,'DC-ATL','SKU-10003','USD',date(2026,12,15)))
        self.assertEqual(r['toolCalls'],11)
        self.assertEqual(r['conservativeNetQty'],356)
        self.assertEqual(r['authorization'],'NOT_AUTHORIZED')
        self.assertEqual(r['purchases'],0)
    def test_call_limit(self):
        reader=Reader({}); reader.calls=[{}]*20
        self.assertRaises(RuntimeError,asyncio.run,reader.call('inventory','test',{}))

if __name__=='__main__': unittest.main()
