# Procurement service — read-only foundation
Java 21, existing rollingstone platform parent, MySQL 8. No schema changes. All API operations require ROLE_procurement.read. Default port 8083, audience procurement-api. DB_PASSWORD required; DB_USER defaults procurement_app. Install from parent: python3 procurement-service/register_module.py; mvn -pl procurement-service -am clean verify. Use SELECT-only database privileges. No draft, submit, approve or issue endpoints in this release. Writes require separate transactional policy implementation and testing. Open quantity uses existing view (ISSUED/PARTIALLY_RECEIVED only); do not count receipts twice. Supplier history groups by currency and status (not a combined currency total). Pagination max 100. Query filters accept camelCase names.

- GET /api/v1/purchase-orders: filters warehouse_code supplier_code status po_number
- GET /api/v1/purchase-order-lines: filters warehouse_code supplier_code status po_number product_sku
- GET /api/v1/procurement/order-history: filters warehouse_code supplier_code po_number
- GET /api/v1/procurement/open-order-lines: filters warehouse_code supplier_code status po_number product_sku delivery_status
- GET /api/v1/procurement/budgets: filters warehouse_code status currency budget_code
- GET /api/v1/procurement/pending-approvals: filters warehouse_code supplier_code po_number currency
- GET /api/v1/procurement/approval-policies: filters currency
- GET /api/v1/requisitions: filters warehouse_code status requisition_number
- GET /api/v1/requisition-lines: filters warehouse_code status requisition_number product_sku
- GET /api/v1/procurement/approval-requests: filters po_number warehouse_code supplier_code currency status
- GET /api/v1/procurement/approval-history: filters po_number warehouse_code supplier_code
- GET /api/v1/procurement/outstanding-quantities: filters warehouse_code product_sku
- GET /api/v1/procurement/supplier-history: filters supplier_code currency status
