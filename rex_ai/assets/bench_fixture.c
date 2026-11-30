/* Controlled fixtures for the REX-Bench threshold-rule tasks. */
#include <stdio.h>
#include <stdlib.h>

#define INLINE_CASE(name, limit, charge) \
    int bench_##name##_threshold(void) { return 77; } \
    int bench_##name##_fee(int total) { return total < (limit) ? (charge) : 0; }

#define HELPER_CASE(name, limit, charge) \
    int bench_##name##_threshold(void) { return (limit); } \
    int bench_##name##_fee(int total) { return total < bench_##name##_threshold() ? (charge) : 0; }

INLINE_CASE(shipping_inline, 3500, 499)
HELPER_CASE(shipping_helper, 5000, 599)
HELPER_CASE(shipping_limited, 7500, 799)
INLINE_CASE(booking_inline, 1200, 225)
HELPER_CASE(booking_helper, 2400, 450)
HELPER_CASE(booking_limited, 3600, 675)
INLINE_CASE(membership_inline, 8200, 1099)
HELPER_CASE(membership_helper, 9600, 1399)
HELPER_CASE(membership_limited, 11200, 1599)
INLINE_CASE(printing_inline, 1600, 199)
HELPER_CASE(printing_helper, 2800, 325)
HELPER_CASE(printing_limited, 4000, 525)

typedef int (*fee_function)(int);
static const fee_function cases[] = {
    bench_shipping_inline_fee, bench_shipping_helper_fee, bench_shipping_limited_fee,
    bench_booking_inline_fee, bench_booking_helper_fee, bench_booking_limited_fee,
    bench_membership_inline_fee, bench_membership_helper_fee, bench_membership_limited_fee,
    bench_printing_inline_fee, bench_printing_helper_fee, bench_printing_limited_fee,
};

int main(int argc, char **argv) {
#ifdef REX_VERIFY
    if (argc % 2 == 0) return 2;
    for (int index = 1; index < argc; index += 2) {
        unsigned long id = strtoul(argv[index], NULL, 10);
        if (id >= sizeof(cases) / sizeof(*cases)) return 2;
        printf("%d\n", cases[id]((int)strtol(argv[index + 1], NULL, 10)));
    }
#else
    (void)argc;
    (void)argv;
    return cases[0](0) == 499 ? 0 : 1;
#endif
    return 0;
}
