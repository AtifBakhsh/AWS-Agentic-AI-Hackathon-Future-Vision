---
inclusion: auto
name: Rescue Circle
description: Automated reallocation logic for cancelled surplus food allocations
---

# Rescue Circle Feature

## Overview
Rescue Circle is the key differentiator for MealMatch. When a food allocation is cancelled, the system automatically reallocates the surplus to an eligible rescue recipient before the food expires.

## Workflow

### 1. Cancellation Detection
- Monitor allocation status changes
- Detect cancellations with sufficient time before expiry
- Calculate remaining shelf life

### 2. Eligibility Check
Run deterministic validations:
- Expiry timestamp (must have buffer time for delivery)
- Halal requirements
- Allergen compatibility
- Dietary restrictions
- Recipient capacity
- Delivery window feasibility

### 3. Reallocation Logic
- Query eligible rescue recipients in priority order
- Match against all food safety constraints
- Generate reallocation proposal with Decision Receipt
- If donor opted into Rescue Circle: proceed automatically
- Otherwise: request donor confirmation

### 4. Execution
- Update allocation records
- Notify new recipient
- Update inventory status
- Log reallocation for metrics

## Implementation Notes
- All matching logic must be in Python tool code
- No heuristic or "close enough" matching
- Failed constraints must block reallocation with clear messages
- Track Rescue Circle opt-in status per donor
- Record reallocation metrics for reporting
