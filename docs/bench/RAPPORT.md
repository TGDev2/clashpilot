# Rapport du banc de planification

## Résumé

- Mesure avant : commit `3f6bee79e4130e4242c18a9d4d26f86dd0c20152`.
- Mesure après : commit `0a81fa87362ee78aa5fe26b19e3a41609322626f`.
- Mesures meilleures : 22.
- Mesures moins bonnes : 0.
- Mesures inchangées : 338.
- Couples non comparables (empreinte différente) : 0.
- Scénarios ou moteurs absents d'un côté : 0.
- Verdict de la comparaison : `keep`.

## Performance

Médiane du temps de `POST plans`, en secondes.

### home-small-progress

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.0248 | 0.026016 | x1.05 |
| rollout | 0.093086 | 0.069111 | x0.74 |
| cpsat | 27.390053 | 32.568817 | x1.19 |
| auto | 27.428782 | 32.832872 | x1.20 |

### home-small-strict

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.022202 | 0.021887 | x0.99 |
| rollout | 0.11791 | 0.059206 | x0.50 |
| cpsat | 23.882259 | 32.212248 | x1.35 |
| auto | 24.007357 | 32.06133 | x1.34 |

### home-medium-th-strict

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.035353 | 0.03459 | x0.98 |
| rollout | 2.898984 | 1.892028 | x0.65 |
| cpsat | 30.719338 | 38.665143 | x1.26 |
| auto | 31.310855 | 39.346431 | x1.26 |

### home-large-strict

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.05504 | 0.043628 | x0.79 |
| rollout | 12.049737 | 7.343122 | x0.61 |
| cpsat | 47.256789 | 52.416705 | x1.11 |
| auto | 53.958168 | 57.160531 | x1.06 |

### home-xlarge-progress

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.063365 | 0.049566 | x0.78 |
| rollout | 21.474585 | 9.860337 | x0.46 |
| cpsat | 83.04628 | 68.179728 | x0.82 |
| auto | 112.593255 | 79.842422 | x0.71 |

### home-events-strict

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.02665 | 0.025097 | x0.94 |
| rollout | 0.616082 | 0.427786 | x0.69 |
| cpsat | 41.332148 | 61.487798 | x1.49 |
| auto | 41.668628 | 61.689897 | x1.48 |

### home-war-cwl

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.025922 | 0.027252 | x1.05 |
| rollout | 0.678779 | 0.448816 | x0.66 |
| cpsat | 42.91444 | 58.30082 | x1.36 |
| auto | 43.085305 | 58.407212 | x1.36 |

### home-magic-items

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.025086 | 0.026873 | x1.07 |
| rollout | 0.432082 | 0.295369 | x0.68 |
| cpsat | 42.351445 | 51.817809 | x1.22 |
| auto | 42.361909 | 52.096375 | x1.23 |

### builder-small-strict

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.022916 | 0.021897 | x0.96 |
| rollout | 0.089139 | 0.065215 | x0.73 |
| cpsat | 24.921308 | 37.380884 | x1.50 |
| auto | 24.929771 | 37.4623 | x1.50 |

### builder-medium-progress

| Moteur | Avant | Après | Rapport |
| --- | --- | --- | --- |
| baseline | 0.029511 | 0.02576 | x0.87 |
| rollout | 1.924644 | 1.216022 | x0.63 |
| cpsat | 22.881223 | 30.595128 | x1.34 |
| auto | 23.517419 | 31.080649 | x1.32 |

## Qualité de planification

### home-small-progress

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 24 | 24 | 0 |
| baseline | goal_finish_s | 1797206400 | 1797206400 | 0 |
| baseline | sleep_ends | 7 | 7 | 0 |
| baseline | logins_per_day | 3.259259 | 3.259259 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 244800 | 244800 | 0 |
| baseline | idle_s.lab | 316800 | 316800 | 0 |
| rollout | planned | 24 | 24 | 0 |
| rollout | goal_finish_s | 1797141600 | 1797141600 | 0 |
| rollout | sleep_ends | 1 | 1 | 0 |
| rollout | logins_per_day | 3.166667 | 3.166667 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 115200 | 115200 | 0 |
| rollout | idle_s.lab | 316800 | 316800 | 0 |
| cpsat | planned | 24 | 24 | 0 |
| cpsat | goal_finish_s | 1797141600 | 1797141600 | 0 |
| cpsat | sleep_ends | 1 | 1 | 0 |
| cpsat | logins_per_day | 3.166667 | 3.166667 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.027864 | 0.01019 | -0.017674 |
| cpsat | idle_s.builder | 115200 | 115200 | 0 |
| cpsat | idle_s.lab | 316800 | 316800 | 0 |
| auto | planned | 24 | 24 | 0 |
| auto | goal_finish_s | 1797141600 | 1797141600 | 0 |
| auto | sleep_ends | 1 | 1 | 0 |
| auto | logins_per_day | 3.166667 | 3.166667 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.027864 | 0.01019 | -0.017674 |
| auto | idle_s.builder | 115200 | 115200 | 0 |
| auto | idle_s.lab | 316800 | 316800 | 0 |

### home-small-strict

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 24 | 24 | 0 |
| baseline | goal_finish_s | 1797084000 | 1797084000 | 0 |
| baseline | sleep_ends | 0 | 0 | 0 |
| baseline | logins_per_day | 4.125 | 4.125 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 144000 | 144000 | 0 |
| baseline | idle_s.lab | 331200 | 331200 | 0 |
| rollout | planned | 24 | 24 | 0 |
| rollout | goal_finish_s | 1797084000 | 1797084000 | 0 |
| rollout | sleep_ends | 0 | 0 | 0 |
| rollout | logins_per_day | 4.125 | 4.125 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 144000 | 144000 | 0 |
| rollout | idle_s.lab | 331200 | 331200 | 0 |
| cpsat | planned | 24 | 24 | 0 |
| cpsat | goal_finish_s | 1797084000 | 1797084000 | 0 |
| cpsat | sleep_ends | 0 | 0 | 0 |
| cpsat | logins_per_day | 4.125 | 4.125 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.011172 | 0.001174 | -0.009998 |
| cpsat | idle_s.builder | 144000 | 144000 | 0 |
| cpsat | idle_s.lab | 331200 | 331200 | 0 |
| auto | planned | 24 | 24 | 0 |
| auto | goal_finish_s | 1797084000 | 1797084000 | 0 |
| auto | sleep_ends | 0 | 0 | 0 |
| auto | logins_per_day | 4.125 | 4.125 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.011172 | 0.001174 | -0.009998 |
| auto | idle_s.builder | 144000 | 144000 | 0 |
| auto | idle_s.lab | 331200 | 331200 | 0 |

### home-medium-th-strict

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 110 | 110 | 0 |
| baseline | goal_finish_s | 1797264000 | 1797264000 | 0 |
| baseline | sleep_ends | 0 | 0 | 0 |
| baseline | logins_per_day | 3.994798 | 3.994798 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 2048400 | 2048400 | 0 |
| baseline | idle_s.lab | 820800 | 820800 | 0 |
| rollout | planned | 110 | 110 | 0 |
| rollout | goal_finish_s | 1797249600 | 1797249600 | 0 |
| rollout | sleep_ends | 0 | 0 | 0 |
| rollout | logins_per_day | 3.682705 | 3.682705 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 2048400 | 2048400 | 0 |
| rollout | idle_s.lab | 824400 | 824400 | 0 |
| cpsat | planned | 110 | 110 | 0 |
| cpsat | goal_finish_s | 1797249600 | 1797249600 | 0 |
| cpsat | sleep_ends | 0 | 0 | 0 |
| cpsat | logins_per_day | 3.682705 | 3.682705 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.023657 | 0.010782 | -0.012875 |
| cpsat | idle_s.builder | 2048400 | 2048400 | 0 |
| cpsat | idle_s.lab | 824400 | 824400 | 0 |
| auto | planned | 110 | 110 | 0 |
| auto | goal_finish_s | 1797249600 | 1797249600 | 0 |
| auto | sleep_ends | 0 | 0 | 0 |
| auto | logins_per_day | 3.682705 | 3.682705 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.023657 | 0.010782 | -0.012875 |
| auto | idle_s.builder | 2048400 | 2048400 | 0 |
| auto | idle_s.lab | 824400 | 824400 | 0 |

### home-large-strict

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 300 | 300 | 0 |
| baseline | goal_finish_s | 1796898600 | 1796898600 | 0 |
| baseline | sleep_ends | 0 | 0 | 0 |
| baseline | logins_per_day | 6.023095 | 6.023095 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 3036600 | 3036600 | 0 |
| baseline | idle_s.lab | 1229400 | 1229400 | 0 |
| rollout | planned | 300 | 300 | 0 |
| rollout | goal_finish_s | 1796898600 | 1796898600 | 0 |
| rollout | sleep_ends | 0 | 0 | 0 |
| rollout | logins_per_day | 6.875676 | 6.875676 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 1335600 | 1335600 | 0 |
| rollout | idle_s.lab | 932400 | 932400 | 0 |
| cpsat | planned | 300 | 300 | 0 |
| cpsat | goal_finish_s | 1796898600 | 1796898600 | 0 |
| cpsat | sleep_ends | 0 | 0 | 0 |
| cpsat | logins_per_day | 6.183784 | 6.183784 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | — | — | = |
| cpsat | idle_s.builder | 1335600 | 1335600 | 0 |
| cpsat | idle_s.lab | 932400 | 932400 | 0 |
| auto | planned | 300 | 300 | 0 |
| auto | goal_finish_s | 1796898600 | 1796898600 | 0 |
| auto | sleep_ends | 0 | 0 | 0 |
| auto | logins_per_day | 6.183784 | 6.183784 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | — | — | = |
| auto | idle_s.builder | 1335600 | 1335600 | 0 |
| auto | idle_s.lab | 932400 | 932400 | 0 |

### home-xlarge-progress

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 400 | 400 | 0 |
| baseline | goal_finish_s | 1799346600 | 1799346600 | 0 |
| baseline | sleep_ends | 147 | 147 | 0 |
| baseline | logins_per_day | 5.488434 | 5.488434 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 3700800 | 3700800 | 0 |
| baseline | idle_s.lab | 928800 | 928800 | 0 |
| rollout | planned | 400 | 400 | 0 |
| rollout | goal_finish_s | 1799440200 | 1799440200 | 0 |
| rollout | sleep_ends | 92 | 92 | 0 |
| rollout | logins_per_day | 3.772524 | 3.772524 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 4262400 | 4262400 | 0 |
| rollout | idle_s.lab | 1159200 | 1159200 | 0 |
| cpsat | planned | 400 | 400 | 0 |
| cpsat | goal_finish_s | 1799440200 | 1799440200 | 0 |
| cpsat | sleep_ends | 72 | 72 | 0 |
| cpsat | logins_per_day | 3.711182 | 3.680511 | -0.030671 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | — | — | = |
| cpsat | idle_s.builder | 4262400 | 4262400 | 0 |
| cpsat | idle_s.lab | 1159200 | 1159200 | 0 |
| auto | planned | 400 | 400 | 0 |
| auto | goal_finish_s | 1799440200 | 1799440200 | 0 |
| auto | sleep_ends | 72 | 72 | 0 |
| auto | logins_per_day | 3.711182 | 3.680511 | -0.030671 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | — | — | = |
| auto | idle_s.builder | 4262400 | 4262400 | 0 |
| auto | idle_s.lab | 1159200 | 1159200 | 0 |

### home-events-strict

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 58 | 58 | 0 |
| baseline | goal_finish_s | 1797408000 | 1797408000 | 0 |
| baseline | sleep_ends | 0 | 0 | 0 |
| baseline | logins_per_day | 5.284404 | 5.284404 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 144000 | 144000 | 0 |
| baseline | idle_s.lab | 264240 | 264240 | 0 |
| rollout | planned | 60 | 60 | 0 |
| rollout | goal_finish_s | 1797422400 | 1797422400 | 0 |
| rollout | sleep_ends | 0 | 0 | 0 |
| rollout | logins_per_day | 5.189189 | 5.189189 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 63360 | 63360 | 0 |
| rollout | idle_s.lab | 278640 | 278640 | 0 |
| cpsat | planned | 58 | 59 | +1 |
| cpsat | goal_finish_s | 1797868200 | 1797843000 | -25200 |
| cpsat | sleep_ends | 0 | 0 | 0 |
| cpsat | logins_per_day | 3.400482 | 3.399902 | -0.00058 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.553207 | 0.022442 | -0.530764 |
| cpsat | idle_s.builder | 1445400 | 1312200 | -133200 |
| cpsat | idle_s.lab | 1062900 | 685500 | -377400 |
| auto | planned | 60 | 60 | 0 |
| auto | goal_finish_s | 1797422400 | 1797422400 | 0 |
| auto | sleep_ends | 0 | 0 | 0 |
| auto | logins_per_day | 5.189189 | 5.189189 | 0 |
| auto | proof.kind | heuristic | heuristic | = |
| auto | proof.gap | — | — | = |
| auto | idle_s.builder | 63360 | 63360 | 0 |
| auto | idle_s.lab | 278640 | 278640 | 0 |

### home-war-cwl

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 60 | 60 | 0 |
| baseline | goal_finish_s | 1797206400 | 1797206400 | 0 |
| baseline | sleep_ends | 16 | 16 | 0 |
| baseline | logins_per_day | 4.888889 | 4.888889 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 385200 | 385200 | 0 |
| baseline | idle_s.lab | 316800 | 316800 | 0 |
| rollout | planned | 60 | 60 | 0 |
| rollout | goal_finish_s | 1797184800 | 1797184800 | 0 |
| rollout | sleep_ends | 7 | 7 | 0 |
| rollout | logins_per_day | 5.692308 | 5.692308 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 298800 | 298800 | 0 |
| rollout | idle_s.lab | 345600 | 345600 | 0 |
| cpsat | planned | 60 | 60 | 0 |
| cpsat | goal_finish_s | 1797184800 | 1797184800 | 0 |
| cpsat | sleep_ends | 7 | 7 | 0 |
| cpsat | logins_per_day | 5.692308 | 5.692308 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.034755 | 0.026292 | -0.008463 |
| cpsat | idle_s.builder | 298800 | 298800 | 0 |
| cpsat | idle_s.lab | 345600 | 345600 | 0 |
| auto | planned | 60 | 60 | 0 |
| auto | goal_finish_s | 1797184800 | 1797184800 | 0 |
| auto | sleep_ends | 7 | 7 | 0 |
| auto | logins_per_day | 5.692308 | 5.692308 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.034755 | 0.026292 | -0.008463 |
| auto | idle_s.builder | 298800 | 298800 | 0 |
| auto | idle_s.lab | 345600 | 345600 | 0 |

### home-magic-items

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 50 | 50 | 0 |
| baseline | goal_finish_s | 1797159600 | 1797159600 | 0 |
| baseline | sleep_ends | 11 | 11 | 0 |
| baseline | logins_per_day | 4.993289 | 4.993289 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 226800 | 226800 | 0 |
| baseline | idle_s.lab | 342000 | 342000 | 0 |
| rollout | planned | 50 | 50 | 0 |
| rollout | goal_finish_s | 1797159600 | 1797159600 | 0 |
| rollout | sleep_ends | 7 | 7 | 0 |
| rollout | logins_per_day | 4.993289 | 4.993289 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 226800 | 226800 | 0 |
| rollout | idle_s.lab | 334800 | 334800 | 0 |
| cpsat | planned | 50 | 50 | 0 |
| cpsat | goal_finish_s | 1797192300 | 1797192300 | 0 |
| cpsat | sleep_ends | 6 | 5 | -1 |
| cpsat | logins_per_day | 4.55456 | 4.55456 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.029338 | 0.021511 | -0.007827 |
| cpsat | idle_s.builder | 324900 | 324900 | 0 |
| cpsat | idle_s.lab | 334800 | 334800 | 0 |
| auto | planned | 50 | 50 | 0 |
| auto | goal_finish_s | 1797192300 | 1797192300 | 0 |
| auto | sleep_ends | 6 | 5 | -1 |
| auto | logins_per_day | 4.55456 | 4.55456 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.029338 | 0.021511 | -0.007827 |
| auto | idle_s.builder | 324900 | 324900 | 0 |
| auto | idle_s.lab | 334800 | 334800 | 0 |

### builder-small-strict

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 24 | 24 | 0 |
| baseline | goal_finish_s | 1797087600 | 1797087600 | 0 |
| baseline | sleep_ends | 0 | 0 | 0 |
| baseline | logins_per_day | 4.093023 | 4.093023 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 82800 | 82800 | 0 |
| baseline | idle_s.lab | 338400 | 338400 | 0 |
| rollout | planned | 24 | 24 | 0 |
| rollout | goal_finish_s | 1797091200 | 1797091200 | 0 |
| rollout | sleep_ends | 0 | 0 | 0 |
| rollout | logins_per_day | 3.692308 | 3.692308 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 90000 | 90000 | 0 |
| rollout | idle_s.lab | 345600 | 345600 | 0 |
| cpsat | planned | 24 | 24 | 0 |
| cpsat | goal_finish_s | 1797091200 | 1797091200 | 0 |
| cpsat | sleep_ends | 0 | 0 | 0 |
| cpsat | logins_per_day | 3.692308 | 3.692308 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | 0.016286 | 0.00221 | -0.014075 |
| cpsat | idle_s.builder | 90000 | 90000 | 0 |
| cpsat | idle_s.lab | 345600 | 345600 | 0 |
| auto | planned | 24 | 24 | 0 |
| auto | goal_finish_s | 1797091200 | 1797091200 | 0 |
| auto | sleep_ends | 0 | 0 | 0 |
| auto | logins_per_day | 3.692308 | 3.692308 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | 0.016286 | 0.00221 | -0.014075 |
| auto | idle_s.builder | 90000 | 90000 | 0 |
| auto | idle_s.lab | 345600 | 345600 | 0 |

### builder-medium-progress

| Moteur | Mesure | Avant | Après | Écart |
| --- | --- | --- | --- | --- |
| baseline | planned | 90 | 90 | 0 |
| baseline | goal_finish_s | 1796796000 | 1796796000 | 0 |
| baseline | sleep_ends | 27 | 27 | 0 |
| baseline | logins_per_day | 4.377358 | 4.377358 | 0 |
| baseline | proof.kind | heuristic | heuristic | = |
| baseline | proof.gap | — | — | = |
| baseline | idle_s.builder | 604800 | 604800 | 0 |
| baseline | idle_s.lab | 252000 | 252000 | 0 |
| rollout | planned | 90 | 90 | 0 |
| rollout | goal_finish_s | 1796796000 | 1796796000 | 0 |
| rollout | sleep_ends | 10 | 10 | 0 |
| rollout | logins_per_day | 4.150943 | 4.150943 | 0 |
| rollout | proof.kind | heuristic | heuristic | = |
| rollout | proof.gap | — | — | = |
| rollout | idle_s.builder | 604800 | 604800 | 0 |
| rollout | idle_s.lab | 288000 | 288000 | 0 |
| cpsat | planned | 90 | 90 | 0 |
| cpsat | goal_finish_s | 1796796000 | 1796796000 | 0 |
| cpsat | sleep_ends | 9 | 9 | 0 |
| cpsat | logins_per_day | 3.849057 | 3.849057 | 0 |
| cpsat | proof.kind | feasible | feasible | = |
| cpsat | proof.gap | — | — | = |
| cpsat | idle_s.builder | 604800 | 604800 | 0 |
| cpsat | idle_s.lab | 288000 | 288000 | 0 |
| auto | planned | 90 | 90 | 0 |
| auto | goal_finish_s | 1796796000 | 1796796000 | 0 |
| auto | sleep_ends | 9 | 9 | 0 |
| auto | logins_per_day | 3.849057 | 3.849057 | 0 |
| auto | proof.kind | feasible | feasible | = |
| auto | proof.gap | — | — | = |
| auto | idle_s.builder | 604800 | 604800 | 0 |
| auto | idle_s.lab | 288000 | 288000 | 0 |

## Maintenabilité

Plus petit est meilleur ; la durée de la vérification n'est une régression qu'au double.

| Mesure | Avant | Après | Écart |
| --- | --- | --- | --- |
| engine.files | 26 | 26 | 0 |
| engine.loc | 6525 | 5595 | -930 |
| engine.functions | 336 | 297 | -39 |
| engine.complexity_sum | 1818 | 1537 | -281 |
| engine.complexity_max | 34 | 29 | -5 |
| backend.files | 66 | 64 | -2 |
| backend.loc | 11860 | 10634 | -1226 |
| backend.functions | 590 | 544 | -46 |
| backend.complexity_sum | 2636 | 2331 | -305 |
| backend.complexity_max | 34 | 33 | -1 |
| frontend.files | 80 | 82 | +2 |
| frontend.loc | 19528 | 20026 | +498 |
| verify.verify_seconds | 99.6 | 123.1 | +23.5 |

## Régressions

- maintainability · frontend · files : 80 → 82
  Le dossier frontend/src compte 82 fichiers .ts/.tsx contre 80 : le code de l'application en perd 3 (60 contre 57, page Ressources, StockChart et panneau de ressources supprimés) et les fichiers de test en gagnent 5 (25 contre 20 : sept tests d'acceptation ajoutés par les tâches T05 à T18, deux fichiers supprimés avec les ressources). La mesure compte les tests ; le code livré a diminué.
- maintainability · frontend · loc : 19528 → 20026
  +498 lignes de code, entièrement dues aux tests : le code de l'application passe de 10308 à 9431 lignes (-877, dont les types générés de l'API 2895 -> 2603) tandis que les fichiers de test passent de 9220 à 10595 lignes (+1375, tests d'acceptation de l'absence des ressources, du Pass or, de la lecture de saisie échouée et de l'aide des modes). La mesure compte les tests ; elle n'est pas corrigée ici.

## Expériences gardées

### default-budget — Moteur et budget de calcul par défaut

- Thème : objective.
- Hypothèse : Le moteur par défaut de POST plans est auto (rollout puis CP-SAT, le meilleur score simulé), profil fast, avec PlannerConfig max_rollouts 2000, solver_max_deterministic_time 20 et solver_max_time_s 60. Dans la mesure de engine-set, cpsat et auto finissent tous les scénarios en preuve feasible au bout de leur budget (aucun optimal_window) : le budget du solveur borne encore la recherche. Un budget déterministe plus grand devrait améliorer des plans ou des écarts sans rien dégrader, au prix d'un temps qui reste sous le double ; un budget plus petit devrait raccourcir les temps sans changer les plans.
- Verdict du banc : `keep`.
- Changements :
  - planning/registry.py : PlannerConfig.solver_max_deterministic_time 20.0 -> 30.0 et, en conséquence, solver_max_time_s (profil fast) 60.0 -> 90.0 ; tests/unit/test_strict_rollout_guards.py suit ces deux défauts ; commit 625eb3b. max_rollouts reste 2000 et le moteur par défaut reste auto.
- Notes : Moteur par défaut de POST plans : `auto`, gardé (inchangé, profil fast). Il se fonde sur les mesures de engine-set (baseline au commit cd875a6) : auto n'est dominé par aucun moteur ; contre cpsat il gagne home-events-strict (planned 60 contre 58, goal_finish_s 1797422400 contre 1797868200, idle_s.builder 63360 contre 1445400, idle_s.lab 278640 contre 1062900), là où CP-SAT rend un plan moins bon que le rollout dont il part, et cpsat n'y garde que logins_per_day (3,40 contre 5,19) et la preuve ; contre rollout il apporte la preuve feasible sur neuf scénarios et de meilleures fins de nuit (home-xlarge-progress sleep_ends 72 contre 92) ; ses temps suivent ceux de cpsat (de 24 à 64 s en repro, une passe). baseline et rollout seuls laisseraient l'utilisateur sans preuve et avec des plans moins bons, cpsat seul garderait le défaut de home-events-strict. Mesure baseline : copie de la candidate de engine-set (aucun fichier de backend/src/clashpilot n'a changé depuis cd875a6), committée seule (128f489). Budgets essayés : 1) solver_max_deterministic_time 10 (sonde hors dépôt, cpsat, dix scénarios, une passe, jugée par la règle de compare contre la baseline) : plans et écarts identiques sur home-small-strict, builder-small-strict, home-small-progress, home-medium-th-strict, home-war-cwl et home-large-strict, mais temps à 55 % seulement (24,1 -> 13,3 s ; 25,2 -> 14,2 s), donc rien de meilleur, et dégradations ailleurs : home-events-strict planned 58 -> 35 et proof.gap 0,037 -> 0,48, home-xlarge-progress sleep_ends 72 -> 76, home-magic-items sleep_ends 6 -> 7, builder-medium-progress sleep_ends 9 -> 10 ; abandonné sans mesure. 2) solver_max_deterministic_time 5 (même sonde) : CP-SAT ne trouve plus mieux que son point de départ, preuve heuristic au lieu de feasible sur sept scénarios et home-xlarge-progress sleep_ends 72 -> 78 ; abandonné sans mesure. 3) max_rollouts : non rejoué, l'expérience rollout-budget (T22) a montré que toute valeur ne change que home-large-strict et home-xlarge-progress et y dégrade un couple ; il reste 2000. 4) solver_max_deterministic_time 30 avec solver_max_time_s 90 (le plafond du profil fast suit le budget déterministe dans la même proportion) : changement committé (625eb3b), candidate mesurée en une passe sur les dix scénarios et les quatre moteurs. compare (baseline -> candidate) : 11 mesures meilleures, aucune moins bonne, verdict keep. Meilleures : home-events-strict cpsat planned 58 -> 59, goal_finish_s 1797868200 -> 1797843000, proof.gap 0,0365 -> 0,0224, idle_s.builder 1445400 -> 1312200, idle_s.lab 1062900 -> 685500 (score 0,8212 -> 0,8353 ; auto y garde le plan du rollout, score 0,8552) ; home-magic-items cpsat et auto sleep_ends 6 -> 5 et proof.gap 0,0255 -> 0,0215 (score 0,8437 -> 0,8477) ; home-xlarge-progress cpsat et auto logins_per_day 3,7112 -> 3,6805 (score 0,74886 -> 0,74889). Les sept autres scénarios gardent les mêmes plans, scores et écarts pour cpsat et auto ; baseline et rollout sont inchangés. Les meilleures mesures sont de qualité et de preuve, aucune moins bonne n'existe : aucun couple n'a eu à être remesuré (point 2 du protocole). Temps de cpsat et auto (repro, une passe) : de 1,17 à 1,51 fois ceux de la baseline (builder-small-strict cpsat 25,2 -> 38,0 s, home-events-strict cpsat 42,3 -> 61,5 s, home-xlarge-progress auto 64,3 -> 79,9 s), sous le double que compare compte comme moins bon. Toutes les entrées de candidate sont ok et sleep_ends vaut 0 dans les cinq scénarios stricts. En profil fast, POST plans sans moteur attend désormais jusqu'à 90 s de CP-SAT après le rollout (60 s avant). Gardé.

### solver-bound — Force de la preuve et de la borne du solveur CP-SAT

- Thème : solver.
- Hypothèse : En profil repro le solveur tourne sans relaxation linéaire : la borne qu'il annonce reste celle de la propagation, chaque tâche à son meilleur créneau comme si les files n'avaient pas de capacité. Une borne qui tarife la capacité des files (relaxation lagrangienne par tranches de temps) se calcule en une à deux secondes après la recherche, est vraie pour toute solution du modèle de fenêtre, et resserre proof.gap sans toucher ni au modèle, ni à la recherche, ni aux plans.
- Verdict du banc : `keep`.
- Changements :
  - planning/solver/bound.py (nouveau, pur) : priced_bound découpe le temps en tranches, écrit la relaxation « au plus un créneau par tâche, au plus capacité x tranche créneaux occupés par file et par tranche, créneaux déjà pris déduits », en tire des prix par (file, tranche) avec GLOP (duaux arrondis à l'entier de l'échelle de l'objectif), puis recalcule la borne en arithmétique entière exacte : constante + somme des prix x créneaux libres + pour chaque tâche max(0, meilleur poids moins l'usage tarifé). La borne est vraie pour tout prix positif ou nul : une réponse inexacte de GLOP la rend moins serrée, jamais fausse ; commits cd9e8cc et 996b70d
  - planning/solver/cpsat.py : _Builder.capacity_bound donne à priced_bound les poids entiers de l'objectif du modèle, les créneaux occupés des tâches figées et des tâches fixées hors fenêtre, et des tranches de 6 h (BOUND_BUCKET_S) ; une variable hors lancements compte à l'extrémité de son domaine qui arrange l'objectif, sauf les connexions : les lancements d'un même créneau prennent chacun une place de leur file, donc chaque lancement perd au moins le poids d'une connexion divisé par le nombre total de places. La preuve feasible d'un modèle non restreint annonce le minimum de la borne de CP-SAT et de celle-ci. Le modèle, les indices et les paramètres de recherche sont inchangés ; optimal_window et le mode restreint (preuve sans borne) aussi
- Notes : Mesure baseline : copie de celle de solver-grid (commit 7f8ed61), aucun fichier de backend/src/clashpilot n'ayant changé depuis. Sonde de départ (hors dépôt, cpsat, home-small-strict) : la borne annoncée par CP-SAT après un temps déterministe de 20 vaut 0,871666513, la borne « chaque tâche à son meilleur créneau » recalculée à la main 0,871669329 : le solveur n'apprend presque rien sur la borne pendant la recherche, d'où le choix de la calculer à côté. Essayé en sondage sur la largeur des tranches (sans le terme des connexions) : sur home-small-strict 24 h donne 0,864570, 6 h 0,861946, 1 h 0,861800 ; sur home-medium-th-strict 6 h 0,843760 en 0,4 s et 1 h 0,842750 en 1,4 s ; sur home-events-strict 6 h 0,858056 en 0,8 s et 1 h 0,857957 en 2,8 s. Retenu : 6 h, l'essentiel du gain pour le tiers du temps. Le terme des connexions enlève encore 0,0003 sur home-small-strict. Sondage de sept scénarios (cpsat) avant de committer : 7 mesures meilleures, aucune moins bonne. Mesure candidate, dix scénarios, une passe : d'abord cpsat et auto (verdict partiel keep), puis baseline et rollout (verdict complet keep : 13 mesures meilleures, 0 moins bonne, 347 inchangées, aucune absente). Les 13 mesures meilleures sont toutes des proof.gap, aucune n'est un temps : pas de passes supplémentaires à prendre. proof.gap, cpsat et auto sauf mention : home-small-strict 0,011172 -> 0,001174 ; builder-small-strict 0,016286 -> 0,002210 ; home-small-progress 0,027864 -> 0,010190 ; home-medium-th-strict 0,023657 -> 0,010782 ; home-war-cwl 0,034755 -> 0,026292 ; home-magic-items 0,029338 -> 0,025480 ; home-events-strict 0,553207 -> 0,036518 (cpsat seul : auto y rend le plan rollout, preuve heuristic, comme avant). Lu dans les deux fichiers de mesure, couple par couple : le score, la qualité (planned, goal_finish_s, idle_s, sleep_ends, logins_per_day) et proof.kind sont identiques dans les 40 couples ; les plans ne changent pas, seule la borne annoncée change. sleep_ends vaut 0 dans les cinq scénarios stricts, pour les quatre moteurs. Temps de cpsat et auto : de +0,2 s (home-small-strict, 23,9 -> 24,1 s) à +1,9 s (home-war-cwl, 42,2 -> 44,1 s ; home-magic-items 41,6 -> 43,5 s), loin du facteur 2. Inchangés par construction : builder-medium-progress, home-large-strict et home-xlarge-progress, en créneaux restreints, gardent une preuve feasible sans borne (la borne ne vaudrait que pour le modèle complet, qui n'y est pas construit). Une première écriture ajoutait les termes des lignes de capacité un par un (6 s pour les 137 617 couples de home-war-cwl, la bibliothèque relit la ligne à chaque ajout) ; la mesure candidate prise sur ce code (commit a556730, même verdict partiel keep) a été remplacée par celle du code corrigé (commit 996b70d, 1,8 s) : les écarts y diffèrent à la septième décimale (home-war-cwl 0,026292196 -> 0,026292481), GLOP rendant d'autres duaux parmi des duaux équivalents. Le fichier candidate porte le commit cd875a6, celui où baseline et rollout ont été mesurés ; cpsat et auto l'ont été au commit 996b70d, et backend/src est le même aux deux (cd875a6 n'ajoute que le fichier de mesure). Pistes non retenues, et pourquoi : ajouter la borne au modèle comme contrainte, activer la relaxation linéaire en repro, un élagage par dominance, un objectif mieux aligné sur le score simulé ou un indice plus riche changent la recherche, donc les plans : solver-window et solver-grid ont montré qu'un plan différent déplace logins_per_day ou idle_s sur au moins un scénario, ce que la règle stricte classe abandon (solver-grid a mesuré le cas de l'indice complété sur home-events-strict : 60 tâches au lieu de 58, mais logins_per_day 3,40 -> 5,19). Symétries entre ouvriers : le modèle n'a pas de variable d'ouvrier (add_cumulative sur des ouvriers identiques, les places sont coloriées après coup), il n'y a rien à casser. Borne de la date d'objectif tirée de critical.py : aucun des dix scénarios ne donne de poids à l'objectif dans le score (goal = 0, y compris finish_th de home-medium-th-strict, qui agit par les valeurs des tâches), le terme d'objectif est donc absent de leurs modèles et le banc ne pourrait rien en mesurer : non ajoutée. Lecture : avec la borne resserrée, le plan rollout de home-small-strict et de builder-small-strict est à 0,001 et 0,002 de la borne ; le solveur n'a presque rien à y gagner, ce qui explique qu'il y rende le plan de départ. Limites : la borne parle du modèle discrétisé de la fenêtre (la portée de la preuve ne change pas) ; le type de preuve ne change nulle part (optimal_window reste réservé au statut OPTIMAL du solveur) ; l'écart de home-events-strict reste large parce que le plan cpsat y est moins bon que celui de rollout (score 0,821192 contre 0,855161), défaut d'indice connu de solver-grid et laissé tel quel. Aucune valeur épinglée par un test existant n'a changé : aucun défaut de PlannerConfig, aucun texte de portée, aucun plan ; les tests existants passent sans modification.

## Expériences abandonnées

### base-policy — Règle de priorité de la politique de base

- Thème : heuristics.
- Hypothèse : Sans ressource, la valeur d'une tâche vaut sa durée / 3600 avant stratégie : tous les ratios sont égaux (1/3600 exactement) et la politique de base lance la première tâche prête autorisée dans l'ordre des identifiants. Une priorité qui regarde la suite départagerait mieux ces égalités : plus longue chaîne restante, travail débloqué, plus longue durée, ou tâche dont la fin tombe hors du sommeil. En mode progression, choisir parmi les tâches de même ratio la première qui finit éveillée devrait réduire sleep_ends et le temps mort des files sans rien changer au mode strict, où une fin en sommeil est déjà refusée.
- Verdict du banc : `abandon`.
- Changements :
  - planning/heuristics/baseline.py : State.start_first_allowed lance, parmi les tâches prêtes autorisées du meilleur ratio, la première dont la fin tombe hors du sommeil (la première autorisée sinon), en parcourant les tâches dans l'ordre et en s'arrêtant à la première qui finit éveillée ; l'ordre de State.pending, _choice_key, les candidats, le budget et la trace du rollout sont inchangés ; commit 684aca6, retiré par 42e484f
- Notes : Mesure baseline : copie de la mesure candidate de solver-bound (commit cd875a6), aucun fichier de backend/src/clashpilot n'ayant changé depuis, committée seule (31c5c31) avant le changement. Règles essayées en sondage (sonde hors dépôt qui remplace la clé de tri de State.pending ou le choix au lancement, moteurs baseline et rollout, dix scénarios, une passe, jugée couple par couple contre la baseline par la règle de compare, temps exclus) : 1) ratio arrondi à 9 chiffres, identifiant ensuite : aucun plan ne bouge (les ratios sont exactement égaux, deux valeurs distinctes seulement dans home-war-cwl) ; 2) plus longue chaîne restante (durée de la tâche plus la plus longue chaîne de ses dépendants, l'équivalent de chain_s de critical.py sur toutes les tâches) en cas d'égalité de ratio : 44 mesures meilleures, 26 moins bonnes, 17 couples dégradés ; 3) travail débloqué (somme des durées des dépendants transitifs) : 42 meilleures, 34 moins bonnes, 19 couples ; 4) plus longue durée d'abord : 40 meilleures, 36 moins bonnes, 17 couples ; 5) fin éveillée (la règle mesurée) : 30 meilleures, 13 moins bonnes, 10 couples ; 6) fin éveillée puis plus longue chaîne : 51 meilleures, 27 moins bonnes, 18 couples. La règle 5 dégrade le moins de couples et ne change aucun scénario strict : c'est la candidate mesurée. Mesure candidate (baseline et rollout, une passe, commit 684aca6) et verdict partiel de compare : abandon, 30 meilleures, 13 moins bonnes, 137 inchangées, 20 absentes (cpsat et auto, non mesurés après un verdict partiel abandon). Les cinq scénarios stricts ne bougent pas. Dans les cinq autres, le score simulé monte et sleep_ends baisse pour les deux moteurs (home-xlarge-progress baseline : score 0,716740 -> 0,777586, sleep_ends 147 -> 45 ; rollout : 0,738853 -> 0,756448, 92 -> 65 ; builder-medium-progress rollout : sleep_ends 10 -> 2, idle_s.builder 604800 -> 108000), mais logins_per_day se dégrade dans chacun des dix couples modifiés (home-small-progress baseline 3,259259 -> 3,5, rollout 3,166667 -> 3,333333 ; home-xlarge-progress baseline 5,488434 -> 6,94382, rollout 3,772524 -> 4,429796 ; home-war-cwl baseline 4,888889 -> 5,62963, rollout 5,692308 -> 5,798658 ; home-magic-items baseline 4,993289 -> 6,333333, rollout 4,993289 -> 6,089552 ; builder-medium-progress baseline 4,377358 -> 5,289474, rollout 4,150943 -> 5,647059), ainsi que idle_s.lab pour rollout dans home-small-progress (316800 -> 334800) et home-magic-items (334800 -> 342000) et goal_finish_s pour rollout dans builder-medium-progress (1796796000 -> 1796799600, une heure plus tard). Aucune mesure de temps n'a bougé au sens de compare (rollout home-xlarge-progress 9,79 s -> 14,86 s, sous le double), donc aucun couple n'est remesuré. Pourquoi l'abandon : une fin déplacée hors du sommeil tombe dans la journée, alors qu'une fin pendant la nuit était relancée au réveil avec les autres ; le joueur doit donc se connecter à plus d'instants distincts. Ce compromis entre fins en sommeil et connexions se retrouve dans toutes les règles essayées, et la règle stricte de compare refuse toute mesure moins bonne : changement retiré entièrement (commit 42e484f), aucun drapeau ni code mort, aucune valeur épinglée modifiée.

### engine-set — Jeu de moteurs exposés par l'API

- Thème : objective.
- Hypothèse : Quatre moteurs sont enregistrés (baseline, rollout, cpsat, auto). baseline sert aussi de politique interne au rollout, cpsat part déjà du plan du rollout et auto renvoie le meilleur score simulé de rollout et de cpsat : un moteur dominé par un autre sur les dix scénarios (aucune mesure de qualité, de preuve ni de temps meilleure au sens de compare) n'aurait plus de raison d'être un moteur de l'API.
- Verdict du banc : `abandon`.
- Changements :
  - aucun : aucun moteur n'est dominé, les quatre noms restent dans planning/registry.py, GET /api/meta/engines et les valeurs possibles de `engine` sont inchangés ; candidate = copie de baseline
- Notes : Décision consignée : les quatre moteurs sont gardés, aucun n'est retiré. Mesure baseline : copie de la mesure baseline de score-weights (elle-même copie de celle de rollout-budget), prise au commit cd875a6 sur les dix scénarios et les quatre moteurs, une passe ; aucun fichier de backend/src/clashpilot n'a changé depuis (git diff cd875a6 HEAD -- backend/src/clashpilot vide) ; committée seule (628a583). Domination jugée par la règle de compare, moteur contre moteur sur les dix scénarios de cette mesure (fichier avant = le moteur dominant supposé, fichier après = le moteur jugé, compté = items improved). `baseline` : gardé ; il n'est dominé par aucun : contre rollout 23 mesures meilleures (10 temps, par exemple home-xlarge-progress 0,05 s contre 9,8 s, et 13 de qualité : home-xlarge-progress goal_finish_s 1799346600 contre 1799440200, idle_s.builder 3700800 contre 4262400, home-large-strict logins_per_day 6,02 contre 6,88, home-war-cwl logins_per_day 4,89 contre 5,69), contre cpsat 26 (10 temps, 16 de qualité), contre auto 25 (10 temps, 15 de qualité) ; il reste aussi la politique interne du rollout. `rollout` : gardé ; contre baseline 21 mesures meilleures (toutes de qualité : home-xlarge-progress sleep_ends 92 contre 147, builder-medium-progress sleep_ends 10 contre 27), contre cpsat 16 (10 temps et 6 de qualité : home-events-strict planned 60 contre 58, goal_finish_s 1797422400 contre 1797868200, idle_s.builder 63360 contre 1445400 ; home-magic-items goal_finish_s 1797159600 contre 1797192300), contre auto 12 (10 temps, home-magic-items goal_finish_s et idle_s.builder 226800 contre 324900). `cpsat` : gardé ; contre baseline 30 mesures meilleures, contre rollout 18 (preuve feasible au lieu de heuristic sur les dix scénarios, home-xlarge-progress sleep_ends 72 contre 92, home-events-strict logins_per_day 3,40 contre 5,19), contre auto 2 (home-events-strict : logins_per_day 3,40 contre 5,19 et preuve feasible contre heuristic, auto y ayant pris le plan du rollout). `auto` : gardé ; contre baseline 31 mesures meilleures, contre rollout 16 (preuve feasible sur neuf scénarios, home-xlarge-progress sleep_ends 72 contre 92), contre cpsat 4 (home-events-strict : planned 60 contre 58, goal_finish_s 1797422400 contre 1797868200, idle_s.builder 63360 contre 1445400, idle_s.lab 278640 contre 1062900) : auto apporte bien quelque chose de plus que cpsat, le scénario où CP-SAT, au bout de son budget, rend un plan moins bon que son point de départ. Aucun temps de moteur gardé n'est meilleur ni pire : les temps d'une passe ne décident rien ici. Aucun retrait, donc aucun test gelé, aucune interface ni aucune valeur épinglée touchés (pinned_changes vide) et aucun gain de maintenabilité à mesurer (node scripts/bench.mjs maintainability n'a pas lieu d'être comparé avant et après). candidate est la copie de baseline : compare ne trouve rien de meilleur, le verdict est abandon et kept vaut false, la décision (tout garder) est celle de ces notes.

### rollout-budget — Budget d'évaluations du rollout et coût de la trace

- Thème : heuristics.
- Hypothèse : Le rollout dépense son budget (max_rollouts = 2000) en complétions entières par la politique de base. Beaucoup de candidats d'une décision mènent à un état qu'une complétion précédente a déjà traversé (même instant, mêmes lancements), et cpsat et auto rejouent la trace hors budget, auto une fois de plus. Réutiliser le score des complétions déjà faites, tirer la trace des évaluations déjà faites ou changer max_rollouts devrait soit garder les plans en réduisant nettement le temps, soit acheter plus d'évaluations utiles au même coût.
- Verdict du banc : `abandon`.
- Changements :
  - planning/heuristics/rollout.py : _Run.evaluate garde, pour les 8 premiers états (REUSE_DEPTH) que traverse chaque complétion, la clé (instant, dernier lancement, ensemble des lignes (tâche, début, fin)) avec le score obtenu, et rend ce score sans compléter de nouveau quand un candidat atteint l'un de ces états ; l'évaluation reste comptée dans le budget, donc plans et traces sont ceux d'avant ; planning/heuristics/baseline.py : State.complete prend un rappel facultatif visit appelé après chaque pas, la règle de la politique de base est inchangée ; commit 8600a27, retiré par 174a148
- Notes : Mesure baseline : copie de la mesure baseline de rollout-candidates (abandonnée), elle-même copie de celle de base-policy (commit cd875a6, quatre moteurs) ; aucun fichier de backend/src/clashpilot n'a changé depuis (le changement de rollout-candidates est retiré par 3644bd4, git diff cd875a6 HEAD -- backend/src/clashpilot vide) ; committée seule (57e2195) avant le changement. Sondage hors dépôt (sonde qui remplace _Run.evaluate ou le budget de _Run, moteur rollout, une passe, jugée couple par couple contre la baseline par la règle de compare) : 1) réutilisation des complétions comptée dans le budget, clé (instant, dernier lancement, ensemble des lignes (tâche, début, fin)) gardée pour les 8 premiers états de chaque complétion : 26 à 37 % des évaluations reprennent un score déjà calculé (home-large-strict 537 sur 1620, home-xlarge-progress 722 sur 2000, home-medium-th-strict 275 sur 856) ; en complétant quand même chaque reprise, le score repris est égal au bit près au score recalculé à chaque fois (0 écart sur les dix scénarios) ; plans inchangés dans les dix scénarios ; en mode comptage (chaque candidat complété, reprises seulement comptées), garder 32 ou 400 états par complétion au lieu de 8 ne reprend pas davantage (home-large-strict 562 sur 1620 dans les deux cas, home-xlarge-progress 744 sur 2000 contre 742) et ralentit (400 états : home-large-strict 7,36 s -> 37,48 s) ; une clé qui tient compte de l'ordre et des emplacements reprend moins (332 sur 1620, 456 sur 2000). 2) Même réutilisation, mais gratuite (hors budget) : plus d'évaluations distinctes dans les deux scénarios où le budget est court (1792 dans home-large-strict, 2854 dans home-xlarge-progress), les plans bougent : 5 mesures meilleures, 3 moins bonnes, 2 couples dégradés (home-large-strict idle_s.builder 1335600 -> 1542600 et idle_s.lab 932400 -> 970200, home-xlarge-progress logins_per_day 3,772524 -> 3,924724). 3) max_rollouts 1000 : 6 meilleures, 6 moins bonnes, 4 couples dégradés (home-xlarge-progress sleep_ends 92 -> 104 et logins_per_day 3,772524 -> 4,093023, home-large-strict idle_s.builder 1335600 -> 2280600, builder-medium-progress logins_per_day 4,150943 -> 4,301887, home-medium-th-strict logins_per_day 3,682705 -> 3,803279), temps divisé par deux sur les deux grands scénarios (7,36 -> 4,23 s, 9,79 -> 5,48 s). 4) max_rollouts 4000 : 6 meilleures, 3 moins bonnes, 2 couples dégradés (home-large-strict idle_s.builder 1335600 -> 1389600, home-xlarge-progress logins_per_day 3,772524 -> 4,391953 et temps 9,79 -> 20,44 s, plus du double). 5) Coût de la trace, mesuré dans auto (sonde qui chronomètre replay_trace) : home-large-strict, auto 43,38 s dont rollout 7,35 s, trace rejouée par cpsat 4,11 s puis de nouveau par auto 4,08 s ; home-xlarge-progress, 64,29 s dont rollout 9,86 s, traces 11,46 s et 11,50 s. Tirer la trace d'auto de celle que cpsat a déjà rejouée (identique quand cpsat gagne), ou compter la trace dans le budget, retirerait au plus 9 à 18 % du temps d'auto, sans bouger aucun plan : jamais le facteur 2 qui rend un temps meilleur au sens de compare, donc aucune mesure meilleure possible ; cette piste n'a pas été mesurée. La variante 1 est la seule qui ne dégrade rien : c'est la candidate mesurée. Mesure candidate (baseline, rollout et auto, puisque la trace rejouée passe par la même évaluation ; une passe, commit 8600a27) : sur les 30 couples, qualité, preuve et score identiques à la baseline ; verdict partiel de compare : abandon, 0 mesure meilleure, 0 moins bonne, 270 inchangées, 10 absentes (cpsat, non mesuré après un verdict partiel abandon). Temps : rollout home-large-strict 7,357 -> 5,509 s (x 0,75), home-xlarge-progress 9,793 -> 6,914 s (x 0,71), home-medium-th-strict 1,877 -> 1,404 s (x 0,75), les autres scénarios x 0,85 à x 0,92 ; auto x 0,95 à x 1,01 (home-large-strict 43,371 -> 41,409 s, home-xlarge-progress 64,346 -> 61,620 s) ; aucun temps n'atteint la moitié ni le double, donc aucun couple n'est remesuré. Pourquoi l'abandon : la réutilisation est exacte et laisse plans et traces identiques, mais elle ne gagne qu'un quart du temps du rollout, sous le facteur 2 que compare exige pour un temps ; sans aucune mesure meilleure, le verdict est abandon (SPEC 4.6). Les variantes qui donnent au budget plus d'évaluations (réutilisation gratuite, max_rollouts 4000) ou moins (1000) déplacent les plans des deux scénarios à budget court et dégradent au moins deux couples. Changement retiré entièrement (commit 174a148 : réutilisation et rappel visit de State.complete), aucun drapeau ni code mort, aucune valeur épinglée modifiée (PlannerConfig.max_rollouts reste 2000).

### rollout-candidates — Choix des candidats évalués par le rollout

- Thème : heuristics.
- Hypothèse : Quand le budget est court (K = budget restant / tâches en attente, 5 ou 6 au début des scénarios de 300 et 400 tâches), le rollout n'évalue que les K premières tâches prêtes dans l'ordre du ratio. Comme tous les ratios valent 1/3600 avant stratégie, ce sont en pratique les K premiers identifiants : souvent plusieurs instances du même objet, ou une seule file. Répartir les K candidats sur des objets (chaînes) différents puis sur les files ferait évaluer des décisions réellement différentes ; départager les scores égaux par la durée ou la chaîne restante plutôt que par l'identifiant préférerait le lancement qui débloque le plus.
- Verdict du banc : `abandon`.
- Changements :
  - planning/heuristics/rollout.py : _Run.candidates réordonne les tâches prêtes avant la coupe aux K premières par _spread (une tâche par data_id d'abord, dans l'ordre du ratio, puis les autres ; ensuite prises file par file à tour de rôle, la première tâche restant en tête) ; _choice_key, la règle stricte, le budget, la trace et la politique de base sont inchangés ; commit f49b1a7, retiré par 3644bd4
- Notes : Mesure baseline : copie de la mesure baseline de base-policy (commit cd875a6, quatre moteurs), aucun fichier de backend/src/clashpilot n'ayant changé depuis (git diff cd875a6 HEAD -- backend/src/clashpilot vide), committée seule (6fdaa3b) avant le changement. Sondage hors dépôt (sonde qui remplace _Run.candidates, moteur rollout, une passe, jugée couple par couple contre la baseline par la règle de compare, temps exclus) : le budget n'est court que dans deux scénarios, home-large-strict (244 décisions sur 312) et home-xlarge-progress (443 sur 459) ; dans les huit autres, toutes les tâches prêtes sont toujours évaluées et aucun ordre de candidats ne peut changer le plan. Ordres de candidats essayés sur ces deux scénarios : 1) files à tour de rôle : 3 mesures meilleures, 2 moins bonnes, 2 couples dégradés (home-large-strict idle_s.builder 1335600 -> 1389600, home-xlarge-progress logins_per_day 3,772524 -> 3,925879) ; 2) un objet (data_id) par candidat d'abord : 2 meilleures, 4 moins bonnes, 2 couples ; 3) objets puis files (la variante mesurée) : 6 meilleures, 2 moins bonnes, 2 couples ; 4) tâches lançables tout de suite d'abord : 1 meilleure, 2 moins bonnes (home-large-strict idle_s.builder 1335600 -> 1848600), home-xlarge-progress inchangé ; 5) plus longue chaîne restante d'abord : 3 meilleures, 4 moins bonnes (home-xlarge-progress idle_s.builder 4262400 -> 8938800, goal_finish_s plus tard) ; 6) files à tour de rôle puis plus longue chaîne : 2 meilleures, 6 moins bonnes. Départage des scores égaux, essayé sur les dix scénarios (le meilleur score est partagé par plusieurs tâches dans 30 à 50 % des décisions : 131 sur 312 dans home-large-strict, 226 sur 459 dans home-xlarge-progress, 56 sur 119 dans home-medium-th-strict) : 7) la plus longue tâche d'abord : 10 meilleures, 6 moins bonnes, 4 couples dégradés, dont le scénario strict home-small-strict (logins_per_day 4,125 -> 4,131148, idle_s.lab 331200 -> 349200) ; 8) la plus longue chaîne restante d'abord : 14 meilleures, 10 moins bonnes, 7 couples. Les départages changent aussi _choice_key, épinglé par le test gelé E08. La variante 3 dégrade le moins de couples pour le plus de mesures meilleures parmi les ordres, sans toucher _choice_key : c'est la candidate mesurée. Mesure candidate (baseline et rollout, une passe, commit f49b1a7) et verdict partiel de compare : abandon, 6 meilleures, 2 moins bonnes, 172 inchangées, 20 absentes (cpsat et auto, non mesurés après un verdict partiel abandon). Meilleures : home-large-strict rollout logins_per_day 6,875676 -> 6,820375 et idle_s.lab 932400 -> 883800 ; home-xlarge-progress rollout goal_finish_s 1799440200 -> 1799397000 (12 h plus tôt), sleep_ends 92 -> 91, idle_s.builder 4262400 -> 4003200, idle_s.lab 1159200 -> 1110600. Moins bonnes : home-large-strict rollout idle_s.builder 1335600 -> 1416600 ; home-xlarge-progress rollout logins_per_day 3,772524 -> 3,924724. Score simulé : home-large-strict rollout 0,790833 -> 0,788029 (plus bas), home-xlarge-progress rollout 0,738853 -> 0,739563. Les huit autres scénarios et le moteur baseline ne bougent pas ; aucun temps n'a bougé au sens de compare, donc aucun couple n'est remesuré. Pourquoi l'abandon : des candidats plus variés font évaluer des tâches du labo ou d'autres objets, et le plan choisi laisse un ouvrier inactif plus longtemps dans home-large-strict (score simulé plus bas), tandis que dans home-xlarge-progress il finit plus tôt mais demande plus de connexions par jour. La règle stricte de compare refuse toute mesure moins bonne : changement retiré entièrement (commit 3644bd4), aucun drapeau ni code mort, aucune valeur épinglée modifiée.

### score-weights — Termes et poids du score par défaut

- Thème : objective.
- Hypothèse : Le score par défaut (valeur actualisée, moins objectif, inactivité, fins de nuit, connexions par jour, perturbation, plus fins préférées ; poids value 1, idle 0,1, night 0,2, logins 0,05, preferred 0,1) a été réglé quand le problème portait encore une économie. Maintenant qu'il est purement temporel, le terme d'inactivité, part du temps de file libre sur tout l'horizon, distingue mal deux plans qui finissent tôt, et le terme de connexions peut faire attendre un ouvrier en mode progress. Une inactivité mesurée jusqu'à la dernière fin, ou un terme de date de fin (du plan ou de l'ensemble courant), ou un autre équilibre des poids devrait avancer les dates et réduire l'inactivité sans ajouter de connexion ni de fin de nuit.
- Verdict du banc : `abandon`.
- Changements :
  - planning/objective.py : champ Objective.finish (0 par défaut) et terme - finish x (dernière fin des tâches planifiées - now) / horizon (0 sans tâche planifiée) ; planning/service.py : DEFAULT_OBJECTIVE prend finish = 0,3 (les poids de strategies.json sont inchangés, les stratégies gardent donc finish = 0) ; planning/solver/cpsat.py : _Builder._finish_terms modélise ce terme (variable plan_end >= fin de chaque candidat retenu et des affectations fixées, coefficient -finish / horizon, indice tiré du plan de départ) ; commit 0905db8, retiré par 075dff2
- Notes : Mesure baseline : copie de la mesure baseline de rollout-budget (abandonnée), prise au commit cd875a6 sur les quatre moteurs ; aucun fichier de backend/src/clashpilot n'a changé depuis (git diff cd875a6 HEAD -- backend/src/clashpilot vide) ; committée seule (b7280e2) avant le changement. Sondage hors dépôt (sonde qui remplace DEFAULT_OBJECTIVE ou la fonction score dans les modules qui l'importent, une passe, jugée couple par couple contre la baseline par la règle de compare ; témoin sans changement identique à la baseline), moteur rollout sauf mention : 1) poids seuls : idle 0,3 ne change que home-events-strict (connexions 5,189189 -> 4,672566 mais date d'objectif 1797422400 -> 1797436800 et inactivité ouvrier 63360 -> 105840 s) ; idle 0,05 ne change aucune qualité sur home-small-progress, home-small-strict et builder-medium-progress ; logins 0,02 : home-small-progress connexions 3,166667 -> 3,333333, builder-medium-progress fins de nuit 10 -> 8 mais connexions 4,150943 -> 4,679245 ; logins 0 : home-small-progress connexions 3,166667 -> 3,333333, builder-medium-progress inactivité ouvrier 604800 -> 216000 s et fins de nuit 10 -> 8 mais connexions 4,150943 -> 5,617021 et inactivité labo 288000 -> 356400 s. Réponse à la question posée : oui, en mode progress le terme de connexions fait attendre un ouvrier (builder-medium-progress : 388 800 s d'inactivité ouvrier en échange de 1,47 connexion par jour de moins) ; le retirer ou l'alléger ajoute des connexions, ce que le verdict strict refuse. 2) inactivité mesurée jusqu'à la dernière fin au lieu de l'horizon (poids 0,1) : meilleure sur home-medium-th-strict (inactivité ouvrier 2048400 -> 1782000 s, labo 824400 -> 795600 s, connexions 3,682705 -> 3,672131), mais builder-medium-progress connexions 4,150943 -> 4,37785, home-events-strict date d'objectif 1797422400 -> 1797487200 et inactivité ouvrier 63360 -> 250560 s, home-large-strict inactivité ouvrier 1335600 -> 1416600 s, home-xlarge-progress fins de nuit 92 -> 94, builder-small-strict connexions 3,692308 -> 3,9375 : cinq scénarios dégradés. 3) date de fin de l'ensemble courant (tâches de current_level_ids, une tâche non planifiée comptée à la fin de l'horizon) : poids 0,3 : meilleure sur home-war-cwl (fins de nuit 7 -> 6, connexions 5,692308 -> 5,538462), mais home-small-progress connexions 3,166667 -> 3,5, builder-small-strict connexions 3,692308 -> 3,9375, home-events-strict connexions 5,189189 -> 5,274725, home-large-strict inactivité ouvrier 1335600 -> 1848600 s, home-xlarge-progress fins de nuit 92 -> 94 ; poids 1,0 : en plus home-events-strict date d'objectif 1797422400 -> 1797487200. 4) date de fin du plan (dernière fin des tâches planifiées) : poids 0,1 sans effet sur les trois petits scénarios ; poids 0,3 retenu comme candidat, le moins dégradant au sondage (quatre scénarios dégradés pour rollout, contre cinq pour les réglages 2 et 3). Mesure candidate (dix scénarios, quatre moteurs, une passe) : compare donne abandon, 34 mesures meilleures et 34 moins bonnes, aucune n'est un temps (rien à remesurer). Meilleures : dates d'objectif plus tôt sur home-xlarge-progress (1799440200 -> 1799409600, rollout, cpsat, auto), home-magic-items (rollout 1797159600 -> 1797123600, cpsat et auto 1797192300 -> 1797123600), builder-small-strict (1797091200 -> 1797084000, trois moteurs), home-events-strict (rollout et auto 1797422400 -> 1797412320) ; moins d'inactivité ouvrier sur ces scénarios ; connexions en baisse sur home-large-strict (rollout 6,875676 -> 6,605898, cpsat et auto 6,183784 -> 5,83378). Moins bonnes : connexions en hausse sur builder-small-strict (3,692308 -> 3,9375, trois moteurs), home-magic-items (rollout 4,993289 -> 5,352518, cpsat et auto 4,55456 -> 5,52518), home-events-strict (rollout et auto 5,189189 -> 5,255474) et home-xlarge-progress (rollout 3,772524 -> 3,782946, cpsat et auto 3,711182 -> 3,72093) ; fins de nuit home-xlarge-progress (rollout 92 -> 94, cpsat et auto 72 -> 74) ; inactivité ouvrier home-large-strict 1335600 -> 1416600 s (trois moteurs) ; home-events-strict cpsat planifie 58 -> 54 tâches, date d'objectif 1797868200 -> 1797890100, inactivité ouvrier 1445400 -> 1789740 s ; inactivité labo home-events-strict (rollout, auto 278640 -> 334800 s) et home-magic-items (cpsat, auto 334800 -> 363600 s) ; écart de preuve de cpsat et auto plus grand sur home-small-progress, home-small-strict, builder-small-strict, home-events-strict et home-magic-items (la borne ne compte la variable plan_end qu'à son plus petit domaine). baseline n'est pas touché (sa règle ne lit pas le score) ; home-medium-th-strict et home-war-cwl sont inchangés (stratégies finish_th et war_cwl, dont les poids ne portent pas finish). Pourquoi abandonnée : chaque réglage essayé avance des dates ou réduit l'inactivité sur certains scénarios et ajoute des connexions par jour, des fins de nuit ou de l'inactivité sur d'autres ; la règle stricte de compare (rien de moins bon sur aucun scénario ni aucun moteur) l'abandonne. Les poids par défaut restent value 1, idle 0,1, night 0,2, logins 0,05, preferred 0,1, sans nouveau terme ; le code est retiré entièrement (075dff2), aucune valeur épinglée ne change.

### solver-grid — Grille de temps et instants de lancement du solveur CP-SAT

- Thème : solver.
- Hypothèse : La grille de 300 s porte bien plus d'instants de lancement que le problème n'en a d'utiles : rien n'y bouge qu'aux débuts de fenêtre de disponibilité et aux fins de tâche possibles. Limiter les instants au réseau de ces points de décision (pas = pgcd, depuis now, des bornes du calendrier, des modificateurs et des fenêtres de héros, des fins des tâches figées, des instants du plan rollout et des durées effectives) réduit le modèle, supprime l'arrondi des durées hors grille, fait sortir les grands scénarios des créneaux restreints, et donne des plans cpsat et auto au moins aussi bons dans le même temps déterministe de 20.
- Verdict du banc : `abandon`.
- Changements :
  - cpsat.py : _decision_step(problem, starting, floor) calcule ce pgcd et remplace la grille de PlannerConfig.solver_grid_s (300 s) quand il vaut au moins 300 s, sinon la grille de 300 s reste ; commit e80c60a, retiré par 13cdb93
- Notes : La mesure baseline est la copie de celle de solver-window (commit 7f8ed61) : aucun fichier de backend/src/clashpilot n'a changé depuis. Deux formulations essayées en sondage (cpsat seul, une passe, code non commité), une seule mesurée en entier ; la troisième piste (intervalles optionnels à début entier, sans booléen par créneau) n'a pas été essayée : elle demande de réécrire le modèle et le décompte des connexions. 1) Grille de 60 s, sur home-small-strict, home-events-strict et home-medium-th-strict : les trois modèles dépassent 200 000 couples et passent en créneaux restreints (preuve feasible sans borne, 0,1 s, 0,7 s et 21 s au lieu de 24 s, 41 s et 30 s). logins_per_day s'améliore sur home-small-strict (4,125 -> 3,9375) et home-medium-th-strict (3,682705 -> 3,120936), home-events-strict retrouve ses 60 tâches, mais idle_s.lab de home-small-strict se dégrade (331 200 -> 345 600) et logins_per_day de home-events-strict aussi (3,400482 -> 4,864865) : verdict abandon dès ces trois scénarios, non mesurée en entier. 2) Réseau des points de décision, mesuré en entier (cpsat et auto, dix scénarios, une passe, commit e80c60a). Pas obtenu : 3600 s sur home-small-progress, home-small-strict, home-war-cwl, home-magic-items, builder-small-strict et builder-medium-progress, 1800 s sur home-medium-th-strict, home-large-strict et home-xlarge-progress, 720 s sur home-events-strict (durées à 80 % sous l'événement : 2880 s par heure, hors de la grille de 300 s). Le modèle passe de 38 220 à 3 185 couples sur home-small-strict, de 137 617 à 11 480 sur home-war-cwl, de 97 316 à 40 546 sur home-events-strict ; builder-medium-progress, home-large-strict et home-xlarge-progress quittent les créneaux restreints (17 695, 26 392 et 41 582 couples, preuve avec borne). Verdict partiel de compare : abandon, 32 mesures meilleures et 21 moins bonnes, 127 inchangées ; le protocole s'arrête là, baseline et rollout ne sont pas remesurés. Moins bonnes, cpsat et auto sauf mention : home-small-progress goal_finish_s (1797141600 -> 1797174000, 9 h plus tard), logins_per_day (3,166667 -> 3,607843), idle_s.builder (115 200 -> 144 000) et idle_s.lab (316 800 -> 504 000) ; home-large-strict logins_per_day (6,183784 -> 6,875676) ; home-xlarge-progress sleep_ends (72 -> 87) et logins_per_day (3,711182 -> 3,895208) ; home-events-strict logins_per_day (3,400482 -> 5,189189, cpsat seul) ; home-magic-items logins_per_day (4,55456 -> 5,454545) et idle_s.lab (334 800 -> 363 600) ; builder-medium-progress logins_per_day (3,849057 -> 4,377358). Meilleures : proof.gap sur les sept scénarios qui avaient une borne (home-events-strict cpsat 0,553207 -> 0,052422, home-small-progress 0,027864 -> 0,023566, home-magic-items 0,029338 -> 0,023872, les autres à la quatrième décimale) ; home-events-strict cpsat planned (58 -> 60), goal_finish_s (1797868200 -> 1797422400, 5 jours plus tôt), idle_s.builder (1 445 400 -> 63 360) et idle_s.lab (1 062 900 -> 278 640), et proof.kind de auto (heuristic -> feasible) ; sleep_ends de home-small-progress (1 -> 0), home-magic-items (6 -> 4) et builder-medium-progress (9 -> 2) ; goal_finish_s (1797192300 -> 1797177600) et idle_s.builder (324 900 -> 280 800) de home-magic-items ; seconds.median de home-war-cwl (42 s -> 20 s) et home-magic-items (42 s -> 17 s). Lecture, d'après le score enregistré dans les mesures : sur home-small-strict, home-medium-th-strict, home-war-cwl et builder-small-strict, un modèle six à douze fois plus petit rend encore le plan de rollout (même score avant et après) avec un écart à peine réduit : la grille n'est pas ce qui retient le solveur. Le score monte sur home-small-progress (0,845094 -> 0,849212), builder-medium-progress (0,823874 -> 0,837216) et home-events-strict cpsat (0,821192 -> 0,855161, le score de rollout), au prix de lancements à plus d'instants distincts. Il baisse sur home-magic-items (0,843712 -> 0,843585), home-large-strict (0,791156 -> 0,790833, le plan de rollout) et home-xlarge-progress (0,748858 -> 0,742175) : le modèle complet de 26 392 ou 41 582 couples fait moins bien en temps déterministe 20 que les créneaux restreints, comme solver-window l'avait vu avec un seuil plus haut. Sur home-events-strict, 23 des 60 lancements du plan rollout tombent hors de la grille de 300 s : l'indice donné au solveur est incomplet et le plan cpsat y est moins bon que celui de rollout (58 tâches, fin 5 jours plus tard) ; le réseau de 720 s corrige ce défaut, mais logins_per_day remonte alors à la valeur de rollout (5,189189) et compte comme une dégradation. Limite de la formulation : elle n'agit que si now, les bornes et les durées sont alignés, comme dans les scénarios du banc ; avec l'horloge réelle le pgcd tombe sous 300 s et la grille reste. Le changement est retiré : la grille de 300 s, l'arrondi des durées et le mode restreint au-delà de 200 000 couples sont inchangés.

### solver-window — Fenêtre du solveur CP-SAT et seuil de taille du modèle

- Thème : solver.
- Hypothèse : Sans la chaîne de stock, le modèle CP-SAT est plus léger : une fenêtre plus longue (28 jours au lieu de 14) ou un seuil max_candidates plus haut (au-delà de 200 000 couples) tient dans le même temps déterministe de 20 et améliore la qualité des plans cpsat et auto.
- Verdict du banc : `abandon`.
- Changements :
  - PlannerConfig.solver_window_days : 14 -> 28 (seuil max_candidates inchangé à 200 000), commit b81f24c, retiré par 7ddd707
- Notes : Valeurs essayées en sondage (cpsat seul, sur home-small-strict, home-events-strict, home-large-strict, home-xlarge-progress, home-magic-items) : fenêtre 14 j / seuil 200 000 (référence), 28 j / 200 000, 14 j / 1 000 000, 28 j / 1 000 000. 14 j / 1 000 000 rend le modèle complet sur home-large-strict (158 352 couples) et home-xlarge-progress (249 492) : le solveur n'y dépasse pas le plan rollout (connexions par jour 6,18 -> 6,88, fins pendant le sommeil 72 -> 92) et prend 60 s et 86 s au lieu de 40 s et 53 s. 28 j / 1 000 000 dégrade home-events-strict (fin d'objectif plus tardive de 13 jours, inactivité x2,8) et home-magic-items rend un plan refusé par le simulateur (solver_invalid_plan) en 343 s. Seule la valeur 28 j / 200 000 a été mesurée en entier (cpsat et auto, dix scénarios, une passe). Verdict partiel abandon : 25 mesures meilleures mais 10 moins bonnes. Dégradées : proof.gap de home-small-strict (0,011172 -> 0,011174) et de builder-small-strict (0,016286 -> 0,016293), cpsat et auto ; idle_s.builder de home-large-strict (1 335 600 -> 1 353 600), cpsat et auto ; sleep_ends de home-xlarge-progress (72 -> 74), cpsat et auto ; planned de home-events-strict cpsat (58 -> 56) et ses logins_per_day (3,40 -> 3,68). Les gains (home-events-strict, home-war-cwl, home-magic-items) viennent de ce que leur modèle de 28 jours dépasse 200 000 couples et passe en créneaux restreints : le solveur n'y garde que les créneaux du plan rollout, sans borne. Sur les petits scénarios, le modèle double (38 220 -> 81 564 couples sur home-small-strict) pour le même plan, 40 % plus lentement. Le changement est retiré : le défaut reste 14 jours, le seuil 200 000.

## Mode suivi (information)

Variante informative de la mesure avant (mode suivi), jamais comparée.

| Scénario | Moteur | Planifiées | Fin de l'objectif | Inactivité | Preuve | Médiane |
| --- | --- | --- | --- | --- | --- | --- |
| home-small-strict | baseline | 24 | 1797084000 | 475200 | heuristic | 0.02427 |
| home-small-strict | rollout | 24 | 1797084000 | 475200 | heuristic | 0.079496 |
| home-small-strict | cpsat | 24 | 1797084000 | 475200 | feasible | 133.676579 |
| home-small-strict | auto | 24 | 1797084000 | 475200 | feasible | 133.74431 |
| home-medium-th-strict | baseline | 110 | 1797264000 | 2869200 | heuristic | 0.038253 |
| home-medium-th-strict | rollout | 110 | 1797249600 | 2872800 | heuristic | 3.002701 |
| home-medium-th-strict | cpsat | 110 | 1797249600 | 2872800 | feasible | 32.806837 |
| home-medium-th-strict | auto | 110 | 1797249600 | 2872800 | feasible | 33.356759 |
