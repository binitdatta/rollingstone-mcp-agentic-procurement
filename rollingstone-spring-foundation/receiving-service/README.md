# Receiving service
Java 21 / Spring Boot / shared platform starter. Read only, role receiving.read, audience receiving-api. Default port 8084. Existing receiving_db schema; no schema initialization. Use a dedicated rollingstone_receiving_app MySQL account with SELECT only. Set DB_PASSWORD securely.

Run register_module.py from the extracted module and `mvn -pl receiving-service -am clean verify` from the parent.

All list endpoints accept page (0-based), size (1–100), and listed filters in snake_case or camelCase. Raw ASN/outbox payloads and receipt idempotency keys intentionally excluded. Outbound events are not published. Outstanding shipment quantities are based on accepted goods, not necessarily inventory available; do not add to open PO quantities without reconciliation.

- GET /api/v1/inbound-shipments — shipment_number, po_number, supplier_code, warehouse_code, status
- GET /api/v1/inbound-shipment-lines — shipment_number, po_number, supplier_code, warehouse_code, status, product_sku
- GET /api/v1/receiving/open-inbound-lines — shipment_number, po_number, supplier_code, warehouse_code, status, product_sku
- GET /api/v1/receiving/overdue-shipments — shipment_number, po_number, supplier_code, warehouse_code, status, product_sku
- GET /api/v1/receiving/asns — asn_number, shipment_number, po_number, supplier_code, warehouse_code, source_system
- GET /api/v1/goods-receipts — receipt_number, shipment_number, po_number, supplier_code, warehouse_code
- GET /api/v1/goods-receipt-lines — receipt_number, shipment_number, po_number, supplier_code, warehouse_code, product_sku
- GET /api/v1/receiving/quality-inspections — inspection_number, receipt_number, shipment_number, po_number, supplier_code, warehouse_code, status
- GET /api/v1/receiving/quality-inspection-lines — inspection_number, receipt_number, shipment_number, po_number, supplier_code, warehouse_code, status, product_sku
- GET /api/v1/receiving/discrepancies — discrepancy_number, discrepancy_type, status, shipment_number, po_number, supplier_code, warehouse_code, product_sku
- GET /api/v1/receiving/open-discrepancies — discrepancy_number, discrepancy_type, status, po_number, supplier_code, warehouse_code, product_sku
- GET /api/v1/receiving/supplier-quality — supplier_code
- GET /api/v1/receiving/shipment-history — shipment_number, po_number, supplier_code, warehouse_code, new_status
- GET /api/v1/receiving/outstanding-quantities — warehouse_code, product_sku
- GET /api/v1/receiving/outbox-status — event_type, status, receipt_number, shipment_number, po_number, supplier_code, warehouse_code
- GET /api/v1/inbound-shipments/{number}
