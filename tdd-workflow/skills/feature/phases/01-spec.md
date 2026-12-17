# Phase 1: SPEC

## Goal
Define types, API contracts, and task cards that builders will implement.

## Agent
Delegate to the `spec-writer` agent with the feature name and in-scope layers.

## Steps
1. Define shared types in `shared/types/`
2. Define the API contract (request/response schemas, endpoints)
3. Create task cards — one per builder, describing what to build and which failures
   there would hurt
4. Name the owner's questions about the feature (who uses it, how often, where people
   stop) and the outcome moments that answer them. When the project keeps an analytics
   tracking plan (its instructions name one), each moment is an entry in that plan with
   its closed properties, recorded where the server confirms the outcome, and the task
   cards say which builder writes it; a feature a member can use ships with its moments,
   never "analytics later"

## Completion
- Types defined and exported
- API contract documented
- Task cards ready for each in-scope builder
- The owner's questions and the moments that answer them named (step 4)
- Mark spec task as completed, move to BUILD phase
