# candidate-model probe configs: python3 mk_cand.py <job> <model_name> <limit_max> <high> <n_conc> <dataset_path> <task>...
# clones qf_ip1.yaml (Inkling, formula, DeepInfra price row) and swaps model, caps, dataset and tasks
import sys,re,os
T=os.environ.get('TEMPLATE','qf_ip1')  # qf_ip1: NL2Repo blocked-network layout; qf_ipds2: plain docker (DeepSWE etc.)
job,model,lmax,high,conc,ds,*tasks=sys.argv[1:]
s=open(f'configs/sweep/{T}.yaml').read()
head,_=s.split('datasets:\n')
head=head.replace(T,job).replace('openai/Inkling-2-Mini',model)
head=head.replace('"limit_max":180000',f'"limit_max":{lmax}').replace('"high":258000',f'"high":{high}')
lm=os.environ.get('LIMIT_MIN')  # optional floor for the formula limit (guard against limit collapse)
if lm: head=head.replace('"limit_max":',f'"limit_min":{lm},"limit_max":')
head=re.sub(r'n_concurrent_trials: \d+',f'n_concurrent_trials: {conc}',head)
open(f'configs/sweep/{job}.yaml','w').write(head+'datasets:\n- path: '+ds+'\n  task_names:\n'+''.join(f'  - {t}\n' for t in tasks))
