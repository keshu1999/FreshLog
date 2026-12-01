# Exploratory checks, LOCA relay L2 (6 archives, 30 units)

## 1. Refused calls
- B0: 137 product-write calls (11 with several products). Refused: 0 calls carrying 0 products, 0 of them changed
- B3: 90 product-write calls (14 with several products). Refused: 22 calls carrying 82 products, 32 of them changed
- B4: 115 product-write calls (8 with several products). Refused: 17 calls carrying 48 products, 25 of them changed

## 2. After the first refusal
- B3: 15 episodes with a refusal. Products written after the first refusal: 61. Episodes that wrote no product after it: 1
- B4: 11 episodes with a refusal. Products written after the first refusal: 52. Episodes that wrote no product after it: 0

## 3 and 4. Units where the system refused something, and where it refused nothing
- B3, 15 units where it refused something: recall 60/134 (45%), B0 in the same units 66/141 (47%). Steps B3 mean 26.1, range 12-46, B0 mean 18.7, range 1-32
- B3, 15 units where it refused nothing: recall 23/144 (16%), B0 in the same units 65/138 (47%). Steps B3 mean 11.6, range 1-36, B0 mean 18.9, range 2-34
- B4, 11 units where it refused something: recall 46/100 (46%), B0 in the same units 36/108 (33%). Steps B4 mean 24.1, range 11-37, B0 mean 15.7, range 1-32
- B4, 19 units where it refused nothing: recall 23/180 (13%), B0 in the same units 95/171 (56%). Steps B4 mean 13.7, range 1-45, B0 mean 20.5, range 4-34

How episodes ended:
- B0: claim_done 21, final text answer 9
- B3: claim_done 21, final text answer 9
- B4: claim_done 23, final text answer 7

## 5. Episodes that reached a stale write
- B0 19/30, B3 15/30, B4 11/30
- by unit (B0 B3 B4, x = reached): r10:x.x r11:.x. r12:x.x r13:xx. r14:xxx r20:xxx r21:xx. r22:x.. r23:x.x r24:xx. r30:x.. r31:x.. r32:..x r33:x.. r34:... r40:... r41:.x. r42:..x r43:.xx r44:xx. r50:..x r51:.x. r52:xx. r53:.x. r54:x.. r60:x.. r61:xx. r62:xx. r63:.xx r64:x.x
- within-unit permutation test of the spread (8): p = 0.1723 (200,000 shuffles, random.Random(0))
