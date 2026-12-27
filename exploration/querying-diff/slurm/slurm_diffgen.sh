#!/bin/bash
#SBATCH --job-name=onset_diffgen
#SBATCH -c 2
#SBATCH --mem 8G
#SBATCH -a 0-2%1
#SBATCH --account=bkantz
#SBATCH --output=logs/diffgen_%A_%a.out
#SBATCH --error=logs/diffgen_%A_%a.err

# Queries of the incremental-edit benchmark, one task per ontology. The edits are phrased by
# agent 3 (AGENT_LLM_*_3 in exploration/querying/.env, Qwen Flash).

cd ..
source ../../backend/.venv/bin/activate

datasets=("dbpedia" "hero-phenoclinical" "uniprot")
python diffgen.py --dataset "${datasets[$SLURM_ARRAY_TASK_ID]}" --generator_agent 3
