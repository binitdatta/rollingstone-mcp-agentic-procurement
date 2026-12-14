package com.rollingstone.platform.supplier;

import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;
public interface SupplierRepository extends JpaRepository<Supplier,Long> { Optional<Supplier> findBySupplierCode(String code); }
