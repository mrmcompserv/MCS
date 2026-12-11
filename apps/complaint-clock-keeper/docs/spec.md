# Acceptance specification

## Intake

- **Given** valid synthetic complaint data
- **When** the ticket is submitted
- **Then** a unique `CLK-...` ID is returned and the ticket is persisted

## Classification

- **Given** `My chequing account was charged an overdraft fee.`
- **When** the ticket is classified
- **Then** labels are `chequing_savings` and `fees_charges`

## Deadline

- **Given** received date `2028-01-10`
- **When** the ticket is created
- **Then** the deadline is `2028-03-06`

## Human review

- **Given** a pending ticket
- **When** a reviewer approves it
- **Then** status becomes `approved` and the audit trail contains
  `human_approval`
- **And** a second approval is rejected

## Out of scope

- Sending letters or messages
- Real customer data
- External model inference
- Automatic approval
