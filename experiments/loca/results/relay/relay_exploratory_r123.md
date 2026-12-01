# Exploratory checks, LOCA relay L2 (3 archives, 15 units)

## 1. Refused calls
- B0: 70 product-write calls (6 with several products). Refused: 0 calls carrying 0 products, 0 of them changed
- B3: 31 product-write calls (4 with several products). Refused: 10 calls carrying 26 products, 14 of them changed
- B4: 58 product-write calls (3 with several products). Refused: 9 calls carrying 18 products, 11 of them changed

## 2. After the first refusal
- B3: 6 episodes with a refusal. Products written after the first refusal: 16. Episodes that wrote no product after it: 1
- B4: 6 episodes with a refusal. Products written after the first refusal: 25. Episodes that wrote no product after it: 0

## 3 and 4. Units where the system refused something, and where it refused nothing
- B3, 6 units where it refused something: recall 15/54 (28%), B0 in the same units 28/54 (52%). Steps B3 mean 19.7, range 12-41, B0 mean 24.0, range 8-32
- B3, 9 units where it refused nothing: recall 12/90 (13%), B0 in the same units 38/84 (45%). Steps B3 mean 9.0, range 1-20, B0 mean 16.9, range 2-33
- B4, 6 units where it refused something: recall 28/54 (52%), B0 in the same units 22/57 (39%). Steps B4 mean 24.0, range 11-37, B0 mean 20.7, range 2-32
- B4, 9 units where it refused nothing: recall 1/87 (1%), B0 in the same units 44/81 (54%). Steps B4 mean 8.7, range 1-32, B0 mean 19.1, range 8-33

How episodes ended:
- B0: claim_done 11, final text answer 4
- B3: claim_done 9, final text answer 6
- B4: claim_done 11, final text answer 4

## 5. Episodes that reached a stale write
- B0 12/15, B3 6/15, B4 6/15
- by unit (B0 B3 B4, x = reached): r10:x.x r11:.x. r12:x.x r13:xx. r14:xxx r20:xxx r21:xx. r22:x.. r23:x.x r24:xx. r30:x.. r31:x.. r32:..x r33:x.. r34:...
- within-unit permutation test of the spread (6): p = 0.1174 (200,000 shuffles, random.Random(0))
