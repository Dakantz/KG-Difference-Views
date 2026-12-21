<template>
    <div class="constraint">
        <OnsetIcon icon="mdi-tag" />
        <span class="constraint_label">{{ query.link.label }}</span>
        <button type="button" class="property_optional" :class="{ property_optional_on: query.optional }"
            :title="query.optional
                ? 'Optional: results without a value are kept (click to require a value)'
                : 'Required: only results with a value (click to make it optional)'"
            @click.stop="query.optional = !query.optional">{{ query.optional ? 'optional' : 'required' }}</button>
    </div>
</template>
<script setup lang="ts">
import { QueryProp } from '@/utils/sparql/representation';
import OnsetIcon from '@/components/ui/OnsetIcon.vue';

const { query } = defineProps({
    query: {
        type: Object as () => QueryProp,
        required: true
    }
})
</script>
<style scoped>
.property_optional {
    margin-left: auto;
    padding: 0 var(--space-1);
    border: 1px solid var(--c-border-ctrl);
    border-radius: var(--radius);
    background: var(--c-surface);
    font-size: var(--fs-xs);
    opacity: 0.6;
    cursor: pointer;
}

.property_optional:hover {
    opacity: 1;
}

.property_optional_on {
    border-style: dashed;
    opacity: 0.9;
}
</style>
