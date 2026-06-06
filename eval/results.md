# Eval Results

- Anchor `today`: **2026-05-22** (latest transaction date)
- Pass rate: **6/6**

| # | Question | Agent | True | Pass | Note |
|---|----------|------:|-----:|:----:|------|
| 1 | What is my current total balance across all my accounts r... | 15,080.00 | 15,080.00 | PASS | ASSET 16922.55 - LIABILITY 1842.55 = net 15080.0 |
| 2 | How much did I spend on food in the last 30 days? | 2,128.14 | 2,128.14 | PASS | Food & Groceries spend in last 30d ending 2026-05-22 |
| 3 | Did my salary come in this month, and if so how much was it? | 8,526.23 | 8,526.23 | PASS | Income INFLOW for 2026-05: 2 txn(s) totalling 8526.23 |
| 4 | What is the single largest transaction over R$500 in the ... | 8,494.98 | 8,494.98 | PASS | largest of 13 txns > 500.0: 'PIX RECEBIDO - EMPRESA XYZ SA - SALARIO' = 8494.98 |
| 5 | What is my biggest recurring expense by average amount? | 2,300.00 | 2,300.00 | PASS | top recurring 'ALUGUEL APARTAMENTO': avg 2300.0 over 6 months |
| 6 | How many distinct recurring expenses do I have, counting ... | 38.00 | 38.00 | PASS | 38 recurring groups: ALUGUEL APARTAMENTO, Nubank, Lucas Ferreira, TRANSFERENCIA P/ POUPANCA, Magazine Luiza, Renner, CONSULTORIO DR SILVA, Carrefour, Posto Ipiranga, Pao de Acucar, SAQUE ATM 24H, Pedro Costa, Enel, Americanas, Extra, Amazon, Outback, Maria Santos, OXXO, Vivo, RESTAURANTE PARRILLA, Drogasil, Rappi, Claro, Drogaria Raia, Sabesp, Uber Eats, iFood, Netflix, Hortifruti, METRO SP RECARGA, Uber, Disney+, Starbucks, 99, CAFE OLA PAULISTA, Spotify, Apple |
