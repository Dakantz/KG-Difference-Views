#!/bin/bash
#SBATCH --job-name=onset_eval_diff
#SBATCH -c 2
#SBATCH --mem 8G
#SBATCH -a 0-8%3
#SBATCH --account=bkantz
#SBATCH --output=logs/eval_diff_%A_%a.out
#SBATCH --error=logs/eval_diff_%A_%a.err

# Incremental edits: 3 ontologies x 3 agents, as in querying/slurm/slurm_eval_agentic.sh
# (agents vary fastest, so running tasks use different agent servers). Resubmitting
# continues the runs that are already in results/.

cd ..
source ../../backend/.venv/bin/activate

datasets=("dbpedia" "hero-phenoclinical" "uniprot")
n_agents=3
python diff-eval-agent.py \
    --dataset "${datasets[$((SLURM_ARRAY_TASK_ID / n_agents))]}" \
    --agent $((SLURM_ARRAY_TASK_ID % n_agents + 1))
