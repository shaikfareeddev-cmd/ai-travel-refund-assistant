# Travel expense guideline – PLACEHOLDER (not an official text)

> Written for the prototype from the placeholder values in config/rules.yaml. It mirrors the
> general structure of German public-sector travel-expense rules but is NOT authoritative.
> Replace with the official guideline documents before any real use.

## 1. Scope and approval
Rule-ID: trip.approval
A business trip (Dienstreise) must be approved before it starts via the travel application
(Dienstreiseantrag). Costs are reimbursed only for the approved purpose, destination and period.
If the actual trip starts or ends more than one day away from the approved dates, the traveller
must explain the difference; HR decides whether the extra days are business or private.

## 2. Submitting a claim
Rule-ID: trip.submission
The claim (Reisekostenabrechnung) is submitted after the trip with all receipts. Receipts can be
uploaded as PDF, photo or scan. The traveller confirms that the data is correct. HR checks the
claim; the assistant only prepares a draft and never approves or pays.
Deadline: placeholder – HR to confirm the period after the end of the trip within which a claim
must be submitted (Ausschlussfrist).

## 3. Daily allowance for meals (per diem, Tagegeld)
### 3.1 Multi-day trips
Rule-ID: per_diem.full_day, per_diem.travel_day
For each full calendar day away from home and office (24 hours) the full daily allowance of
28.00 EUR is paid. On the day of departure and the day of return of a trip with an overnight stay
the partial allowance of 14.00 EUR is paid, regardless of how many hours were spent travelling.

### 3.2 One-day trips
Rule-ID: per_diem.single_day, per_diem.single_day_midnight
For a trip without an overnight stay the partial allowance of 14.00 EUR is paid if the traveller
was away from home and office for more than 8 hours. For 8 hours or less there is no daily
allowance. If a one-day trip runs past midnight without an overnight stay, the hours are added up
and the allowance is assigned to the calendar day with the longer absence.

### 3.3 Meals provided free of charge
Rule-ID: per_diem.meal_deduction, per_diem.full_day.meal_deduction, per_diem.travel_day.meal_deduction
If meals are provided free of charge – by the hotel as part of the room price, at a conference,
or by hosts – the daily allowance is reduced: by 20 percent of the full-day allowance for
breakfast (5.60 EUR) and by 40 percent for lunch and for dinner (11.20 EUR each). The allowance
cannot become negative. Breakfast included in the hotel bill counts as provided on the morning
after each night. Restaurant receipts are not reimbursed separately because meals are covered by
the daily allowance.

### 3.4 Private days
Rule-ID: per_diem.private_day
No daily allowance is paid for days that are used privately, for example a holiday added before
or after the business part of the trip.

## 4. Accommodation (Übernachtungskosten)
### 4.1 Hotel with receipt
Rule-ID: accommodation.receipted
Necessary hotel costs are reimbursed against the hotel invoice up to 100.00 EUR per night
(placeholder). Higher costs can be accepted if the traveller explains why no cheaper
accommodation was available, for example during a trade fair. Nights that belong to private
days are not reimbursed.

### 4.2 Overnight stay without receipt
Rule-ID: accommodation.flat_rate
If no hotel invoice exists, for example when staying with friends, a flat rate of 20.00 EUR per
night may be paid (placeholder).

## 5. Travel costs (Fahrtkosten)
### 5.1 Public transport
Rule-ID: receipted.transport, receipted.local_transport
Train tickets (2nd class), local public transport and approved flights are reimbursed as shown
on the ticket or receipt. If the trip includes private days, HR may limit the reimbursement to
the cost of the direct business journey.

### 5.2 Private car
Rule-ID: mileage.private_car
When using a private car, 0.20 EUR per kilometre is paid, up to 130.00 EUR in total
(placeholder). The distance must be stated.

## 6. Other costs
### 6.1 Conference and registration fees
Rule-ID: receipted.registration
Registration fees for conferences that are part of the approved trip are reimbursed against
the invoice. Meals included in the conference fee count as provided free of charge (see 3.3).

### 6.2 Costs in foreign currency
Rule-ID: foreign_currency
Receipts in a foreign currency are converted by HR using the exchange rate HR applies; the
assistant does not convert amounts.

### 6.3 Unclear costs
Rule-ID: other.manual_check, not_reimbursable.meal
Costs that cannot be assigned to a category are checked individually by HR.
