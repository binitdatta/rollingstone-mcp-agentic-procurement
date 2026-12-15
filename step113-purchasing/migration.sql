-- No enabled production grants. Explicit approval-policy exemption is scoped to an offer version.
CREATE TABLE IF NOT EXISTS procurement_issuance_grant (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 doa_policy_id BIGINT UNSIGNED NOT NULL,
 doa_policy_version INT UNSIGNED NOT NULL,
 approval_policy_id BIGINT UNSIGNED NOT NULL,
 offer_code VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 offer_version BIGINT NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT FALSE,
 valid_until DATETIME(6) NOT NULL,
 approved_by VARCHAR(150) NOT NULL,
 evidence_ref VARCHAR(200) NOT NULL,
 UNIQUE(doa_policy_id,doa_policy_version,approval_policy_id,offer_code,offer_version),
 FOREIGN KEY(doa_policy_id) REFERENCES procurement_doa_policy(id),
 FOREIGN KEY(approval_policy_id) REFERENCES approval_policy(id),
 FOREIGN KEY(offer_code) REFERENCES procurement_sourcing_offer(offer_code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_issuance_outbox (
 purchase_order_id BIGINT UNSIGNED PRIMARY KEY,
 event_id CHAR(36) NOT NULL UNIQUE,
 authorization_mode ENUM('AUTONOMOUS','HUMAN_QUORUM') NOT NULL,
 actor_subject VARCHAR(150) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL,
 payload JSON NOT NULL,
 created_at DATETIME(6) NOT NULL,
 published_at DATETIME(6),
 FOREIGN KEY(purchase_order_id) REFERENCES purchase_order(id)
) ENGINE=InnoDB;
