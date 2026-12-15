"""Pure deterministic, read-only replenishment assessment. No external dependencies."""
from decimal import Decimal
from datetime import date
from collections import defaultdict

D = Decimal

def num(value):
    if isinstance(value, bool): raise ValueError('Boolean is not a quantity')
    d = D(str(value))
    if not d.is_finite(): raise ValueError('Nonfinite number')
    return d

def qty(value):
    d = num(value)
    if d < 0 or d != d.to_integral_value(): raise ValueError('Expected nonnegative integral quantity')
    return int(d)

def day(value): return date.fromisoformat(value)

def round_order(n, multiple):
    if multiple < 1: raise ValueError('Invalid order multiple')
    return ((max(0,n)+multiple-1)//multiple)*multiple

def unique(rows, key):
    out = {}
    for row in rows:
        k = key(row)
        if k in out: raise ValueError('Duplicate source key: '+str(k))
        out[k]=row
    return out

def assess(candidate, policy, availability, open_pos, inbound, discrepancies, suppliers,
           po_lines, orders, budgets, requisitions, *, as_of, currency='USD', supplier_complete=True):
    """Return scenarios, not an order. All filtered records must refer to the selected SKU/location."""
    warehouse, sku = candidate['warehouseCode'], candidate['productSku']
    for rows in ([policy,availability],open_pos,inbound,discrepancies,po_lines,requisitions):
        for row in rows:
            if (row['warehouseCode'],row['productSku']) != (warehouse,sku): raise ValueError('Cross-SKU or warehouse evidence')
    if not policy['enabled']: raise ValueError('Policy disabled')
    available = int(num(availability['availableQty']))
    if num(availability['availableQty']) != available or num(candidate['availableQty']) != available: raise ValueError('Inventory changed or fractional quantity')
    target=qty(policy['targetStockQty']); multiple=qty(policy['orderMultiple']); lead=qty(policy['planningLeadDays'])
    if any(qty(candidate[k])!=qty(policy[k]) for k in ('targetStockQty','reorderPointQty','safetyStockQty')): raise ValueError('Policy changed during read')
    if available > qty(policy['reorderPointQty']): raise ValueError('Not a replenishment candidate')
    gross=max(0,target-available)
    if round_order(gross,multiple)!=qty(candidate['grossReplenishmentQty']): raise ValueError('Gross source calculation mismatch')
    po_key=lambda r:(r['poNumber'],qty(r['lineNumber']))
    ship_key=lambda r:(r['shipmentNumber'],qty(r['poLineNumber']))
    pos=unique(open_pos,po_key); ships=unique(inbound,ship_key)
    risky_pos={r['poNumber'] for r in discrepancies}
    flags=set(); amounts=defaultdict(int); reliable=defaultdict(int); evidence=[]
    from datetime import timedelta
    horizon=as_of+timedelta(days=lead)
    for s in ships.values():
        k=(s['poNumber'],qty(s['poLineNumber'])); n=qty(s['outstandingQty'])
        p=pos.get(k)
        if p is None or p['supplierCode']!=s['supplierCode']:
            flags.add('UNMATCHED_INBOUND'); continue
        amounts[k]+=n
        if (s['status'] in ('IN_TRANSIT','PARTIALLY_RECEIVED') and as_of<=day(s['expectedArrival'][:10])<=horizon
            and p['poNumber'] not in risky_pos): reliable[k]+=n
    total=0; confirmed=0
    for k,p in pos.items():
        n=qty(p['outstandingQty'])
        if n!=qty(p['orderedQty'])-qty(p['receivedQty']): raise ValueError('PO quantity mismatch')
        total+=n
        overdue=day(p['expectedDeliveryDate'])<as_of or p['deliveryStatus']=='OVERDUE'
        if overdue: flags.add('OVERDUE_PO')
        if amounts[k]>n: flags.add('SHIPMENT_EXCEEDS_PO')
        if p['poNumber'] in risky_pos: flags.add('OPEN_RECEIVING_DISCREPANCY')
        credit=0 if overdue or amounts[k]>n or p['poNumber'] in risky_pos else min(n,reliable[k])
        confirmed+=credit
        evidence.append({'poNumber':k[0],'lineNumber':k[1],'outstandingQty':n,'matchedInboundQty':amounts[k],'conservativeCreditQty':credit,'overdue':overdue})
    if discrepancies: flags.add('OPEN_RECEIVING_DISCREPANCY')
    optimistic=max(0,gross-total); conservative=max(0,gross-confirmed)
    suggested=round_order(conservative,multiple)
    # Supplier reference qualifies the organization, not SKU/contract authorization.
    supplier_map=unique(suppliers,lambda r:r['supplierCode'])
    order_map=unique(orders,lambda r:r['poNumber'])
    line_map=unique(po_lines,po_key)
    for k,p in pos.items():
        line=line_map.get(k)
        if not line or line['supplierCode']!=p['supplierCode'] or line['uom']!=availability['uom']:
            raise ValueError('Open PO line missing or unit mismatch')
        if qty(line['orderedQty'])!=qty(p['orderedQty']) or qty(line['receivedQty'])!=qty(p['receivedQty']):
            raise ValueError('Open PO quantities changed during read')
    historical={}; pending=[]
    for line in line_map.values():
        order=order_map.get(line['poNumber'])
        if not order or order['warehouseCode']!=warehouse or order['supplierCode']!=line['supplierCode'] or order['status']!=line['status']:
            raise ValueError('PO header/line evidence inconsistent')
        if line['status'] in ('DRAFT','PENDING_APPROVAL','APPROVED'): pending.append(line['poNumber'])
        if line['status'] not in ('RECEIVED','CLOSED','PARTIALLY_RECEIVED','ISSUED') or order['currency']!=currency: continue
        if line['uom']!=availability['uom'] or day(order['orderDate'])>as_of: continue
        supplier=supplier_map.get(line['supplierCode']); price=num(line['unitPrice'])
        if price<=0 or not supplier or (supplier['status'],supplier['qualificationStatus'],supplier['riskLevel'])!=('ACTIVE','QUALIFIED','LOW'): continue
        rank=(order['orderDate'],line['poNumber'],qty(line['lineNumber']))
        old=historical.get(line['supplierCode'])
        if old is None or rank>old[0]: historical[line['supplierCode']]=(rank,price)
    if pending or any(r['status'] in ('DRAFT','SUBMITTED') for r in requisitions): flags.add('PENDING_PROCUREMENT_EXISTS')
    if not supplier_complete: flags.add('SUPPLIER_CATALOG_INCOMPLETE')
    choices=[{'supplierCode':code,'historicalPo':rank[1],'priceDate':rank[0],'unitPrice':str(price),'estimatedAmount':str(price*suggested),'currency':currency} for code,(rank,price) in sorted(historical.items(),key=lambda t:(t[1][1],t[0]))]
    active=[]
    for b in unique(budgets,lambda r:r['budgetCode']).values():
        if b['warehouseCode']!=warehouse or b['currency']!=currency: raise ValueError('Budget filter mismatch')
        if b['status']=='OPEN' and day(b['periodStart'])<=as_of<=day(b['periodEnd']): active.append(b)
    estimate=choices[0] if choices else None
    budget_status='UNKNOWN'
    if estimate and len(active)==1 and supplier_complete:
        budget_status='ESTIMATED_SUFFICIENT' if num(active[0]['availableAmount'])>=num(estimate['estimatedAmount']) else 'ESTIMATED_INSUFFICIENT'
    if not estimate: flags.add('NO_ELIGIBLE_HISTORICAL_PRICE')
    if len(active)!=1: flags.add('NO_UNAMBIGUOUS_CURRENT_BUDGET')
    if budget_status=='ESTIMATED_INSUFFICIENT': flags.add('ESTIMATED_BUDGET_SHORTFALL')
    return {'warehouseCode':warehouse,'productSku':sku,'asOf':as_of.isoformat(),'uom':availability['uom'],
      'availableQty':available,'targetQty':target,'grossUnroundedQty':gross,'grossRoundedQty':round_order(gross,multiple),
      'orderMultiple':multiple,'planningLeadDays':lead,'supplyHorizon':horizon.isoformat(),
      'openPoQty':total,'conservativeSupplyQty':confirmed,'optimisticNetQty':optimistic,'conservativeNetQty':conservative,
      'optimisticRoundedQty':round_order(optimistic,multiple),'conservativeRoundedQty':suggested,'poReconciliation':evidence,
      'supplierPriceReferences':choices,'budgetStatus':budget_status,'currentBudgets':active,'flags':sorted(flags),
      'decision':'NO_REPLENISHMENT_IN_SCENARIO' if not suggested and not flags else 'REVIEW_REQUIRED',
      'authorization':'NOT_AUTHORIZED','llmCalls':0,'purchases':0,
      'limitations':['Static stock-target scenarios; future demand is not projected.','Read-only observations are not a cross-service atomic snapshot.','Historical prices are not quotes or SKU/contract authorization.','Budget estimate is not a reservation. No DOA approval or transaction is performed.']}
