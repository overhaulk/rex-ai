/* A small, original fixture. All amounts are integer cents. */
int free_shipping_min_cents(void) {
    return 5000;
}

int shipping_fee_cents(int order_total_cents) {
    if (order_total_cents >= free_shipping_min_cents()) {
        return 0;
    }
    return 599;
}

#ifdef REX_VERIFY
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    for (int index = 1; index < argc; index++) {
        printf("%d\n", shipping_fee_cents((int)strtol(argv[index], NULL, 10)));
    }
    return 0;
}
#else
int main(void) {
    return shipping_fee_cents(1200) == 599 ? 0 : 1;
}
#endif
