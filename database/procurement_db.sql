-- RollingStone MCP | Procurement service | MySQL 8.0.16+
-- Independent schema. External supplier, SKU, warehouse and actor references are
-- validated by the service through secured APIs, not cross-schema foreign keys.
CREATE DATABASE IF NOT EXISTS procurement_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE procurement_db;

CREATE TABLE procurement_budget (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 budget_code VARCHAR(40) NOT NULL UNIQUE,
 warehouse_code VARCHAR(30) NOT NULL,
 period_start DATE NOT NULL, period_end DATE NOT NULL,
 currency CHAR(3) NOT NULL DEFAULT 'USD',
 allocated_amount DECIMAL(16,2) NOT NULL,
 status ENUM('OPEN','CLOSED') NOT NULL DEFAULT 'OPEN',
 version BIGINT NOT NULL DEFAULT 0,
 UNIQUE (warehouse_code,period_start,currency),
 UNIQUE (id,warehouse_code,currency),
 CHECK (period_end >= period_start), CHECK (allocated_amount >= 0)
) ENGINE=InnoDB;

CREATE TABLE approval_policy (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 policy_code VARCHAR(40) NOT NULL UNIQUE,
 currency CHAR(3) NOT NULL DEFAULT 'USD',
 min_amount DECIMAL(16,2) NOT NULL, max_amount DECIMAL(16,2),
 required_role VARCHAR(100) NOT NULL DEFAULT 'procurement.approve',
 required_approvals SMALLINT UNSIGNED NOT NULL DEFAULT 1,
 prohibit_self_approval BOOLEAN NOT NULL DEFAULT TRUE,
 effective_from DATE NOT NULL, effective_to DATE,
 enabled BOOLEAN NOT NULL DEFAULT TRUE,
 CHECK (min_amount >= 0 AND (max_amount IS NULL OR max_amount > min_amount)),
 CHECK (required_approvals >= 1), CHECK (effective_to IS NULL OR effective_to >= effective_from)
) ENGINE=InnoDB;

CREATE TABLE purchase_requisition (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 requisition_number VARCHAR(40) NOT NULL UNIQUE,
 warehouse_code VARCHAR(30) NOT NULL,
 status ENUM('DRAFT','SUBMITTED','CONVERTED','CANCELLED') NOT NULL DEFAULT 'DRAFT',
 priority ENUM('LOW','NORMAL','HIGH','CRITICAL') NOT NULL DEFAULT 'NORMAL',
 requested_by VARCHAR(150) NOT NULL, requester_type ENUM('HUMAN','AI') NOT NULL,
 justification VARCHAR(1000) NOT NULL,
 required_by DATE NOT NULL, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 correlation_id VARCHAR(80) NOT NULL, version BIGINT NOT NULL DEFAULT 0,
 INDEX (warehouse_code,status), UNIQUE (id,warehouse_code)
) ENGINE=InnoDB;

CREATE TABLE purchase_requisition_line (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 requisition_id BIGINT UNSIGNED NOT NULL, line_number INT UNSIGNED NOT NULL,
 product_sku VARCHAR(40) NOT NULL, product_name VARCHAR(200) NOT NULL, uom VARCHAR(12) NOT NULL,
 requested_qty INT UNSIGNED NOT NULL, estimated_unit_price DECIMAL(16,4) NOT NULL,
 estimated_amount DECIMAL(16,2) GENERATED ALWAYS AS (ROUND(requested_qty * estimated_unit_price,2)) STORED,
 UNIQUE (requisition_id,line_number), UNIQUE (id,requisition_id,product_sku),
 FOREIGN KEY (requisition_id) REFERENCES purchase_requisition(id),
 CHECK (requested_qty > 0 AND estimated_unit_price >= 0)
) ENGINE=InnoDB;

CREATE TABLE purchase_order (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 po_number VARCHAR(40) NOT NULL UNIQUE,
 requisition_id BIGINT UNSIGNED NOT NULL, budget_id BIGINT UNSIGNED NOT NULL,
 supplier_code VARCHAR(30) NOT NULL, supplier_name VARCHAR(200) NOT NULL,
 contract_number VARCHAR(40) NOT NULL, warehouse_code VARCHAR(30) NOT NULL,
 currency CHAR(3) NOT NULL DEFAULT 'USD',
 status ENUM('DRAFT','PENDING_APPROVAL','APPROVED','ISSUED','PARTIALLY_RECEIVED','RECEIVED','CLOSED','REJECTED','CANCELLED') NOT NULL DEFAULT 'DRAFT',
 created_by VARCHAR(150) NOT NULL, creator_type ENUM('HUMAN','AI') NOT NULL,
 business_justification VARCHAR(1000) NOT NULL,
 order_date DATE NOT NULL, expected_delivery_date DATE NOT NULL,
 issued_at DATETIME(6), created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 correlation_id VARCHAR(80) NOT NULL, idempotency_key VARCHAR(100) NOT NULL UNIQUE,
 version BIGINT NOT NULL DEFAULT 0,
 UNIQUE (id,requisition_id),
 FOREIGN KEY (requisition_id,warehouse_code) REFERENCES purchase_requisition(id,warehouse_code),
 FOREIGN KEY (budget_id,warehouse_code,currency) REFERENCES procurement_budget(id,warehouse_code,currency),
 INDEX (warehouse_code,status,expected_delivery_date), INDEX (supplier_code,status),
 CHECK (expected_delivery_date >= order_date),
 CHECK ((status IN ('ISSUED','PARTIALLY_RECEIVED','RECEIVED','CLOSED') AND issued_at IS NOT NULL) OR status NOT IN ('ISSUED','PARTIALLY_RECEIVED','RECEIVED','CLOSED'))
) ENGINE=InnoDB;

CREATE TABLE purchase_order_line (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 purchase_order_id BIGINT UNSIGNED NOT NULL, requisition_id BIGINT UNSIGNED NOT NULL,
 requisition_line_id BIGINT UNSIGNED NOT NULL, line_number INT UNSIGNED NOT NULL,
 product_sku VARCHAR(40) NOT NULL, supplier_sku VARCHAR(40) NOT NULL,
 product_name VARCHAR(200) NOT NULL, uom VARCHAR(12) NOT NULL,
 ordered_qty INT UNSIGNED NOT NULL, received_qty INT UNSIGNED NOT NULL DEFAULT 0,
 unit_price DECIMAL(16,4) NOT NULL,
 line_amount DECIMAL(16,2) GENERATED ALWAYS AS (ROUND(ordered_qty * unit_price,2)) STORED,
 UNIQUE (purchase_order_id,line_number), INDEX (product_sku),
 FOREIGN KEY (purchase_order_id,requisition_id) REFERENCES purchase_order(id,requisition_id),
 FOREIGN KEY (requisition_line_id,requisition_id,product_sku) REFERENCES purchase_requisition_line(id,requisition_id,product_sku),
 CHECK (ordered_qty > 0 AND received_qty <= ordered_qty AND unit_price >= 0)
) ENGINE=InnoDB;

CREATE TABLE approval_request (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 purchase_order_id BIGINT UNSIGNED NOT NULL, policy_id BIGINT UNSIGNED NOT NULL,
 request_round INT UNSIGNED NOT NULL DEFAULT 1,
 status ENUM('PENDING','APPROVED','REJECTED','CANCELLED') NOT NULL DEFAULT 'PENDING',
 submitted_by VARCHAR(150) NOT NULL, submitted_at DATETIME(6) NOT NULL,
 decided_at DATETIME(6), amount_snapshot DECIMAL(16,2) NOT NULL,
 required_role_snapshot VARCHAR(100) NOT NULL, required_approvals_snapshot SMALLINT UNSIGNED NOT NULL,
 prohibit_self_approval_snapshot BOOLEAN NOT NULL,
 UNIQUE (purchase_order_id,request_round), INDEX (status,submitted_at),
 FOREIGN KEY (purchase_order_id) REFERENCES purchase_order(id), FOREIGN KEY (policy_id) REFERENCES approval_policy(id),
 CHECK (amount_snapshot >= 0 AND required_approvals_snapshot > 0),
 CHECK ((status='PENDING' AND decided_at IS NULL) OR (status<>'PENDING' AND decided_at IS NOT NULL)),
 CHECK (decided_at IS NULL OR decided_at >= submitted_at)
) ENGINE=InnoDB;

CREATE TABLE approval_history (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 approval_request_id BIGINT UNSIGNED NOT NULL,
 decision ENUM('APPROVED','REJECTED') NOT NULL,
 decided_by VARCHAR(150) NOT NULL, actor_type ENUM('HUMAN') NOT NULL DEFAULT 'HUMAN',
 decision_comment VARCHAR(1000) NOT NULL, decided_at DATETIME(6) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL,
 UNIQUE (approval_request_id,decided_by),
 FOREIGN KEY (approval_request_id) REFERENCES approval_request(id)
) ENGINE=InnoDB;

CREATE TABLE purchase_order_status_history (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 purchase_order_id BIGINT UNSIGNED NOT NULL,
 previous_status VARCHAR(30), new_status VARCHAR(30) NOT NULL,
 changed_by VARCHAR(150) NOT NULL, actor_type ENUM('HUMAN','AI','SYSTEM') NOT NULL,
 reason VARCHAR(1000) NOT NULL, changed_at DATETIME(6) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL,
 FOREIGN KEY (purchase_order_id) REFERENCES purchase_order(id), INDEX (purchase_order_id,changed_at,id)
) ENGINE=InnoDB;

CREATE VIEW v_purchase_order_summary AS
SELECT p.*, COALESCE(l.line_count,0) AS line_count, COALESCE(l.order_amount,0) AS order_amount,
 COALESCE(l.ordered_qty,0) AS ordered_qty, COALESCE(l.received_qty,0) AS received_qty
FROM purchase_order p LEFT JOIN (SELECT purchase_order_id,COUNT(*) line_count,SUM(line_amount) order_amount,
 SUM(ordered_qty) ordered_qty,SUM(received_qty) received_qty FROM purchase_order_line GROUP BY purchase_order_id) l ON l.purchase_order_id=p.id;

-- Merchandise-only budget. Closed/received orders remain consumed in their original period.
CREATE VIEW v_procurement_budget_availability AS
SELECT b.*, COALESCE(t.reserved_amount,0) reserved_amount, COALESCE(t.committed_amount,0) committed_amount,
 b.allocated_amount-COALESCE(t.reserved_amount,0)-COALESCE(t.committed_amount,0) available_amount
FROM procurement_budget b LEFT JOIN (
 SELECT budget_id,SUM(CASE WHEN status='PENDING_APPROVAL' THEN order_amount ELSE 0 END) reserved_amount,
 SUM(CASE WHEN status IN ('APPROVED','ISSUED','PARTIALLY_RECEIVED','RECEIVED','CLOSED') THEN order_amount ELSE 0 END) committed_amount
 FROM v_purchase_order_summary GROUP BY budget_id) t ON t.budget_id=b.id;

-- Only issued quantities represent confirmed inbound supply; drafts and pending approvals do not.
CREATE VIEW v_open_purchase_order_lines AS
SELECT p.po_number,p.supplier_code,p.warehouse_code,p.status,p.expected_delivery_date,
 l.line_number,l.product_sku,l.ordered_qty,l.received_qty,l.ordered_qty-l.received_qty outstanding_qty,
 CASE WHEN p.expected_delivery_date<CURRENT_DATE THEN 'OVERDUE' ELSE 'EXPECTED' END delivery_status
FROM purchase_order p JOIN purchase_order_line l ON l.purchase_order_id=p.id
WHERE p.status IN ('ISSUED','PARTIALLY_RECEIVED') AND l.received_qty<l.ordered_qty;

CREATE VIEW v_pending_approvals AS
SELECT a.id approval_request_id,p.po_number,p.warehouse_code,p.supplier_code,p.creator_type,p.created_by,
 a.amount_snapshot,p.currency,a.required_role_snapshot,a.required_approvals_snapshot,a.submitted_at
FROM approval_request a JOIN purchase_order p ON p.id=a.purchase_order_id
WHERE a.status='PENDING' AND p.status='PENDING_APPROVAL';

-- Application transaction requirements: lock budget row before reserving funds;
-- validate aggregate requisition/receipt quantities and state transitions; enforce
-- policy ranges, distinct human approvers and no self-approval; append audit history.
-- Never trust actor names, approval roles or prices supplied by an LLM.
