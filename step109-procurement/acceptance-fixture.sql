-- SYNTHETIC DATA. ONLY for an ephemeral procurement_step109_test_* database.
INSERT INTO procurement_budget(budget_code,warehouse_code,period_start,period_end,currency,allocated_amount,status)
VALUES ('TEST109-BUDGET','TEST109-DC',UTC_DATE()-INTERVAL 1 DAY,UTC_DATE()+INTERVAL 30 DAY,'USD',1000,'OPEN');
INSERT INTO approval_policy(policy_code,currency,min_amount,max_amount,required_role,required_approvals,prohibit_self_approval,effective_from)
VALUES ('TEST109-POLICY','USD',0,750,'procurement.approve',1,TRUE,UTC_DATE()-INTERVAL 1 DAY),
('TEST109-HIGH','USD',750,NULL,'procurement.approve',2,TRUE,UTC_DATE()-INTERVAL 1 DAY);
INSERT INTO procurement_sourcing_offer(offer_code,warehouse_code,product_sku,product_name,uom,supplier_code,supplier_name,supplier_sku,contract_number,currency,unit_price,minimum_qty,order_multiple,max_order_qty,lead_days,valid_from,valid_to,enabled,approved_by,evidence_ref)
VALUES
('TEST109-A','TEST109-DC','TEST109-SKU-A','Synthetic gloves','EA','TEST109-SUP','Synthetic supplier','TEST109-SUP-A','TEST109-C','USD',10.00,10,10,1000,1,UTC_DATE()-INTERVAL 1 DAY,UTC_DATE()+INTERVAL 30 DAY,TRUE,'synthetic-fixture-admin','TEST-ONLY-A'),
('TEST109-B','TEST109-DC','TEST109-SKU-B','Synthetic glasses','EA','TEST109-SUP','Synthetic supplier','TEST109-SUP-B','TEST109-C','USD',10.00,10,10,1000,1,UTC_DATE()-INTERVAL 1 DAY,UTC_DATE()+INTERVAL 30 DAY,TRUE,'synthetic-fixture-admin','TEST-ONLY-B'),
('TEST109-C','TEST109-DC','TEST109-SKU-C','Synthetic vest','EA','TEST109-SUP','Synthetic supplier','TEST109-SUP-C','TEST109-C','USD',10.00,10,10,1000,1,UTC_DATE()-INTERVAL 1 DAY,UTC_DATE()+INTERVAL 30 DAY,TRUE,'synthetic-fixture-admin','TEST-ONLY-C'),
('TEST109-DISABLED','TEST109-DC','TEST109-SKU-D','Synthetic disabled','EA','TEST109-SUP','Synthetic supplier','TEST109-SUP-D','TEST109-C','USD',10.00,10,10,1000,1,UTC_DATE()-INTERVAL 1 DAY,UTC_DATE()+INTERVAL 30 DAY,FALSE,'synthetic-fixture-admin','TEST-ONLY-D');
