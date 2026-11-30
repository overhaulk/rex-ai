# Shipping fee investigation

- Status: verified
- Fixture SHA-256: `b61ed5f7215c5e1419c18e78202705b54ff8a43b168032af0a4f1415eb72126b`
- Provider: Ghidra 12.2
- Model: `rex-qwen25`
- Workflow: supervised
- Checkpoint: [reviewed](checkpoint.json)

## Finding

Orders of at least 5000 cents ship free. Smaller orders cost 599 cents to ship. The rule matched all 4 reference cases ([E1](#e1), [E2](#e2)).

## Fixture checks

A separate harness compiled from the bundled source ran these cases. The executable imported into Ghidra was inspected statically.

| Order (cents) | Expected fee | Actual fee | Result |
| ---: | ---: | ---: | --- |
| 0 | 599 | 599 | Pass |
| 4999 | 599 | 599 | Pass |
| 5000 | 0 | 0 | Pass |
| 5001 | 0 | 0 | Pass |

## Cross-provider PE metadata

Status: **corroborated**

- `M1` · Ghidra 12.2 · x86, 32-bit, image base `0x400000`
- `M2` · LIEF 1.0.0-d05b3499b · x86, 32-bit, image base `0x400000`

| Field | Observations | Result |
| --- | --- | --- |
| architecture | M1 = `x86`, M2 = `x86` | Agree |
| bits | M1 = `32`, M2 = `32` | Agree |
| image_base | M1 = `0x400000`, M2 = `0x400000` | Agree |

Ghidra and LIEF compare PE metadata. Shipping behavior is checked by the separate fixture harness.

## Static evidence

### E1

`shipping_fee_cents` at `0x0040146a`

```c
/* shipping_fee_cents */

undefined4 __cdecl shipping_fee_cents(int param_1)

{
  int iVar1;
  undefined4 uVar2;

  iVar1 = free_shipping_min_cents();
  if (param_1 < iVar1) {
    uVar2 = 599;
  }
  else {
    uVar2 = 0;
  }
  return uVar2;
}
```

### E2

`free_shipping_min_cents` at `0x00401460`

```c
/* free_shipping_min_cents */

undefined4 __cdecl free_shipping_min_cents(void)

{
  return 5000;
}
```

The tool decisions and structured evidence are recorded in [evidence.json](evidence.json).
