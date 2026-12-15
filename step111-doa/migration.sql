-- Additive procurement-local enforcement policy. No enabled production fixtures.
CREATE TABLE IF NOT EXISTS procurement_doa_policy (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 actor_subject VARCHAR(150) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 policy_version INT UNSIGNED NOT NULL,
 currency CHAR(3) NOT NULL, uom VARCHAR(12) NOT NULL,
 autonomous_qty INT UNSIGNED NOT NULL, autonomous_amount DECIMAL(16,2) NOT NULL,
 manager_qty INT UNSIGNED NOT NULL, manager_amount DECIMAL(16,2) NOT NULL,
 director_qty INT UNSIGNED NOT NULL, director_amount DECIMAL(16,2) NOT NULL,
 executive_allowed BOOLEAN NOT NULL DEFAULT FALSE,
 effective_from DATE NOT NULL, effective_to DATE, enabled BOOLEAN NOT NULL DEFAULT FALSE,
 approved_by VARCHAR(150) NOT NULL, evidence_ref VARCHAR(200) NOT NULL,
 UNIQUE(actor_subject,policy_version), INDEX(actor_subject,enabled,effective_from),
 CHECK(autonomous_qty>0 AND autonomous_qty<manager_qty AND manager_qty<director_qty),
 CHECK(autonomous_amount>0 AND autonomous_amount<manager_amount AND manager_amount<director_amount),
 CHECK(effective_to IS NULL OR effective_to>=effective_from)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_doa_guard (
 actor_subject VARCHAR(150) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_doa_risk (
 offer_code VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 offer_version BIGINT NOT NULL,
 risk ENUM('CLEAR','REVIEW','HIGH','BLOCK') NOT NULL,
 valid_until DATETIME(6) NOT NULL, reviewed_by VARCHAR(150) NOT NULL,
 evidence_ref VARCHAR(200) NOT NULL,
 FOREIGN KEY(offer_code) REFERENCES procurement_sourcing_offer(offer_code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_doa_evaluation (
 purchase_order_id BIGINT UNSIGNED PRIMARY KEY,
 policy_id BIGINT UNSIGNED NOT NULL, policy_version INT UNSIGNED NOT NULL,
 actor_subject VARCHAR(150) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 correlation_id VARCHAR(80) NOT NULL,
 decision ENUM('AUTONOMOUS_ELIGIBLE','HUMAN_APPROVAL') NOT NULL,
 required_role VARCHAR(100) NOT NULL, evidence JSON NOT NULL,
 evaluated_at DATETIME(6) NOT NULL,
 FOREIGN KEY(purchase_order_id) REFERENCES purchase_order(id),
 FOREIGN KEY(policy_id) REFERENCES procurement_doa_policy(id),
 INDEX(actor_subject,evaluated_at)
) ENGINE=InnoDB;
