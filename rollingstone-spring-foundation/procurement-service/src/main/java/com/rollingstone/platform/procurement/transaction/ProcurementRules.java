package com.rollingstone.platform.procurement.transaction;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.Objects;
import java.util.regex.Pattern;

/** Pure validation; never uses model-generated pricing or actor data. */
public final class ProcurementRules {
    private ProcurementRules() {}
    private static final Pattern CODE = Pattern.compile("[A-Za-z0-9._:-]+");
    public static String code(String value, int max) {
        if (value == null || value.length() > max || !CODE.matcher(value).matches())
            throw new IllegalArgumentException("Invalid business identifier");
        return value;
    }
    public static String text(String value, int max) {
        if (value == null || value.isBlank() || value.length() > max || value.chars().anyMatch(Character::isISOControl))
            throw new IllegalArgumentException("Invalid text field");
        return value.strip();
    }
    public static void quantity(int qty, int minimum, int multiple, int maximum) {
        if (minimum < 1 || multiple < 1 || maximum < minimum || qty < minimum || qty > maximum || qty > 1_000_000 || qty % multiple != 0)
            throw new IllegalArgumentException("Quantity violates approved offer limits or order multiple");
    }
    public static BigDecimal amount(int qty, BigDecimal price) {
        if (qty < 1 || qty > 1_000_000 || price == null || price.signum() <= 0 || price.scale() > 4)
            throw new IllegalArgumentException("Invalid quantity or price");
        var total = price.multiply(BigDecimal.valueOf(qty)).setScale(2, RoundingMode.HALF_UP);
        if (total.signum() <= 0 || total.precision() > 16) throw new IllegalArgumentException("Amount outside supported bounds");
        return total;
    }
    public static void delivery(LocalDate today, LocalDate required, LocalDate validFrom, LocalDate validTo, int leadDays) {
        Objects.requireNonNull(today); Objects.requireNonNull(validFrom); Objects.requireNonNull(validTo);
        if (required == null || leadDays < 0 || leadDays > 3650 || today.isBefore(validFrom) || today.isAfter(validTo)
                || required.isBefore(today.plusDays(leadDays)) || required.isAfter(validTo))
            throw new IllegalArgumentException("Offer or requested delivery date outside approved validity");
    }
    public static void sufficient(BigDecimal available, BigDecimal amount) {
        if (available == null || amount == null || amount.signum() <= 0 || available.compareTo(amount) < 0)
            throw new IllegalArgumentException("Insufficient available budget");
    }
}
