#!/bin/bash
#SBATCH --job-name=onset_eval_qald
#SBATCH -c 2
#SBATCH --mem 20G
#SBATCH -a 0-4%3
#SBATCH --account=bkantz
#SBATCH --output=logs/eval_qald_%A_%a.out
#SBATCH --error=logs/eval_qald_%A_%a.err

# QALD-9-plus: tasks 0-2 the agents 1-3, tasks 3-4 the constrained pipeline with the local
# models of the DBpedia variants 0-1 (cfg_idx, these load the model in this process).

cd ..
source ../../backend/.venv/bin/activate

if [ "$SLURM_ARRAY_TASK_ID" -lt 3 ]; then
    python qald-eval.py --system agent --agent $((SLURM_ARRAY_TASK_ID + 1))
else
    python qald-eval.py --system constrained --cfg_idx $((SLURM_ARRAY_TASK_ID - 3))
fi
