<template>
    <div class="constraint">
        <span class="constraint_label">{{ constraint.link.label }}</span>
        <select @change="change_operator" :value="constraint.type">
            <option v-for="option in operator_options" :value="option.value">{{ option.label }}</option>
        </select>
        <input type="date" v-model="date_value">
    </div>
</template>
<script setup lang="ts">
import { DateConstraint, NumberConstraintType } from '@/utils/sparql/representation';
import { parseDate, toXsdDate } from '@/utils/dates';
import { ref, watch } from 'vue'

const { constraint } = defineProps({
    constraint: {
        type: Object as () => DateConstraint,
        required: true
    }
})
// the date input's value (YYYY-MM-DD, UTC like the parsed result values); empty for an invalid date
const initial = DateConstraint.toDate(constraint.value)
const date_value = ref(initial ? toXsdDate(initial) : '')

const operator_options = [
    { value: NumberConstraintType.EQUALS, label: '=' },
    { value: NumberConstraintType.GREATER, label: '>' },
    { value: NumberConstraintType.LESS, label: '<' },
]
const change_operator = (event: Event) => {
    const target = event.target as HTMLSelectElement
    constraint.type = target.value as NumberConstraintType
}
watch(date_value, (value) => {
    // a cleared or partly typed date keeps the last valid one
    const date = parseDate(value)
    if (date) {
        constraint.value = date
    }
})
</script>
