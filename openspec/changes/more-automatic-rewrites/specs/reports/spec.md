## ADDED Requirements

### Requirement: A report leads to the model and the line
The report SHALL list each file with its model name and the lines left to do by hand, and give the share of findings rewritten automatically.

#### Scenario: One line to do by hand
- **WHEN** a finding on line 7 of `fct_orders.sql` is left to a human
- **THEN** the report shows `fct_orders` with line 7, and the JSON has `manual_lines: [7]`
