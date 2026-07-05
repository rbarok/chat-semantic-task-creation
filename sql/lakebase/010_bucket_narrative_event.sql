-- Migration 010: bucket_narrative event type for LLM sentiment enrich (Phase 5 — T74)
-- Persona: Lakebase | internal pulse_events only

ALTER TABLE app.pulse_events DROP CONSTRAINT IF EXISTS pulse_events_event_type_check;

ALTER TABLE app.pulse_events ADD CONSTRAINT pulse_events_event_type_check
    CHECK (event_type IN (
        'mood_shift',
        'tension_spike',
        'velocity_spike',
        'queue_surge',
        'current_emerged',
        'support_suggested',
        'task_suggestion',
        'decision_misalignment',
        'bucket_narrative'
    ));
