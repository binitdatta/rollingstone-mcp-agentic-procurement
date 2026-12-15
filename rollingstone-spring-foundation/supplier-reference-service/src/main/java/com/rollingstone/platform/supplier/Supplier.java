package com.rollingstone.platform.supplier;

import jakarta.persistence.*;

@Entity
@Table(name = "supplier")
public class Supplier {
    public enum Status {ACTIVE, ON_HOLD, INACTIVE, PENDING}

    public enum Qualification {QUALIFIED, CONDITIONAL, UNQUALIFIED}

    public enum Risk {LOW, MEDIUM, HIGH}

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "supplier_code", nullable = false, length = 32)
    private String supplierCode;
    @Column(name = "legal_name", nullable = false, length = 160)
    private String legalName;
    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false)
    private Status status;
    @Enumerated(EnumType.STRING)
    @Column(name = "qualification_status", nullable = false)
    private Qualification qualificationStatus;
    @Enumerated(EnumType.STRING)
    @Column(name = "risk_level", nullable = false)
    private Risk riskLevel;
    @Version
    private Long version;

    protected Supplier() {
    }

    public Long getId() {
        return id;
    }

    public String getSupplierCode() {
        return supplierCode;
    }

    public String getLegalName() {
        return legalName;
    }

    public String getStatus() {
        return status.name();
    }

    public String getQualificationStatus() {
        return qualificationStatus.name();
    }

    public String getRiskLevel() {
        return riskLevel.name();
    }
}
