# Exploratory checks, LOCA relay L2 (3 archives, 15 units)

## 1. Refused calls
- B0: 67 product-write calls (5 with several products). Refused: 0 calls carrying 0 products, 0 of them changed
- B3: 59 product-write calls (10 with several products). Refused: 12 calls carrying 56 products, 18 of them changed
- B4: 57 product-write calls (5 with several products). Refused: 8 calls carrying 30 products, 14 of them changed

## 2. After the first refusal
- B3: 9 episodes with a refusal. Products written after the first refusal: 45. Episodes that wrote no product after it: 0
- B4: 5 episodes with a refusal. Products written after the first refusal: 27. Episodes that wrote no product after it: 0

## 3 and 4. Units where the system refused something, and where it refused nothing
- B3, 9 units where it refused something: recall 45/80 (56%), B0 in the same units 38/87 (44%). Steps B3 mean 30.3, range 16-46, B0 mean 15.1, range 1-30
- B3, 6 units where it refused nothing: recall 11/54 (20%), B0 in the same units 27/54 (50%). Steps B3 mean 15.5, range 4-36, B0 mean 21.8, range 2-34
- B4, 5 units where it refused something: recall 18/46 (39%), B0 in the same units 14/51 (27%). Steps B4 mean 24.2, range 21-30, B0 mean 9.8, range 1-23
- B4, 10 units where it refused nothing: recall 22/93 (24%), B0 in the same units 51/90 (57%). Steps B4 mean 18.3, range 1-45, B0 mean 21.8, range 4-34

How episodes ended:
- B0: claim_done 10, final text answer 5
- B3: claim_done 12, final text answer 3
- B4: claim_done 12, final text answer 3

## 5. Episodes that reached a stale write
- B0 7/15, B3 9/15, B4 5/15
- by unit (B0 B3 B4, x = reached): r40:... r41:.x. r42:..x r43:.xx r44:xx. r50:..x r51:.x. r52:xx. r53:.x. r54:x.. r60:x.. r61:xx. r62:xx. r63:.xx r64:x.x
- within-unit permutation test of the spread (4): p = 0.4756 (200,000 shuffles, random.Random(0))
