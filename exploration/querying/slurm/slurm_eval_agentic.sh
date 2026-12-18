#!/bin/bash
#SBATCH --job-name=onset_eval_agent
#SBATCH -c 2
#SBATCH --mem 4000M
#SBATCH -a 0-8%3
#SBATCH --account=bkantz
#SBATCH --output=logs/eval_agent_%A_%a.out
#SBATCH --error=logs/eval_agent_%A_%a.err

# Grid of 3 ontologies x n_agents agents (array size = 3 * n_agents). Agents
# vary fastest, so with the throttle %n_agents the running tasks share one
# ontology and each uses a different agent server. Agent n is configured by
# AGENT_LLM_MODEL_n, AGENT_LLM_BASE_URL_n and AGENT_LLM_API_KEY_n (from .env or
# the submitting environment); config.json reads the unsuffixed AGENT_LLM_*
# variables, its defaults apply to the ones left unset.

cd ..
source ../../backend/.venv/bin/activate

# the agents' AGENT_LLM_*_n (and other settings) from exploration/querying/.env
if [ -f .env ]; then
    set -a
    source .env
    set +a
fi

datasets=("dbpedia" "hero-phenoclinical" "uniprot")
n_agents=3

agent_id=$((SLURM_ARRAY_TASK_ID % n_agents + 1))
dataset_id=$((SLURM_ARRAY_TASK_ID / n_agents))
selected_dataset=${datasets[$dataset_id]}

for var in AGENT_LLM_MODEL AGENT_LLM_BASE_URL AGENT_LLM_API_KEY; do
    suffixed="${var}_${agent_id}"
    if [ -n "${!suffixed}" ]; then
        export "$var=${!suffixed}"
    else
        unset "$var"
    fi
done

if [ -z "$AGENT_LLM_MODEL" ] && [ -z "$AGENT_LLM_BASE_URL" ]; then
    echo "Agent $agent_id is not configured (AGENT_LLM_MODEL_$agent_id / AGENT_LLM_BASE_URL_$agent_id unset), skipping"
    exit 0
fi

echo "dataset: $selected_dataset (id $dataset_id)"
echo "agent $agent_id: model=${AGENT_LLM_MODEL:-<served model>} base_url=${AGENT_LLM_BASE_URL:-<config default>}"

python query-eval-agent.py --dataset "$selected_dataset"
