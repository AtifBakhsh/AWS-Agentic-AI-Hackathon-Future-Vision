---
inclusion: always
---

# Security & Compliance Standards

## Sensitive Data Protection

### Never Commit or Log
- Credentials or API tokens
- AWS access keys or secret keys
- Cognito client secrets or user pool credentials
- `.env` files or environment variable values
- Personal contact information (phone numbers, addresses)
- `cognito_config.json` files

### Allowed in Repository
- `.env.example` with placeholder values only
- Public documentation and configuration templates
- Resource ARNs and public identifiers (after verification)

## Food Safety Constraints

All food safety rules must be **deterministic hard gates in tool code**, not merely prompt instructions.

### Required Validations
1. **Expiry Validation**: Check exact expiry timestamp before allocation
2. **Halal Compliance**: Verify Halal certification for applicable recipients
3. **Allergen Safety**: Block allocations where allergens conflict with recipient restrictions
4. **Dietary Restrictions**: Validate vegetarian, vegan, gluten-free, etc.
5. **Capacity Constraints**: Verify recipient capacity before allocation
6. **Arrival Time Windows**: Ensure delivery can occur within recipient's operating hours

### Implementation Rule
Each constraint must have:
- Explicit validation logic in Python tool code
- Clear failure messages when constraints are violated
- No automatic overrides or "best effort" matching

## Decision Transparency

### Decision Receipts
- Do not reveal internal chain-of-thought or reasoning steps
- Return a **Decision Receipt** showing:
  - Rule checks performed (pass/fail)
  - Tool results and data queries
  - Exclusions and why items were filtered out
  - Recommended next actions
- Keep receipts concise and actionable

### User Consent
- Side effects (notifications, reallocations, deliveries) require confirmation **unless the donor explicitly opted into Rescue Circle**
- Never record a delivery as complete until explicit confirmation received
- Log consent status with each transaction
