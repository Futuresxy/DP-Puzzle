"""Fixed corpus layout and sampling plan shared by generation and replay."""

from pathlib import Path
import sys

TEST = Path(__file__).resolve().parents[2]
ROOT = TEST.parent
sys.path.insert(0, str(TEST))

from reference.exact import DTYPES, FORMATS

CONFIG = dict(frontend='multi', k_fp16=16, local_shift_mag_width=29,
              global_signed_align_width=40, post_scale_norm_extra_stage=0)
SEEDS = (20261130, 20261131, 20261132, 20261133, 20261134)
FLOAT_QUOTAS = {
    'normal_common': 800, 'normal_alignment': 400, 'normal_boundary': 200,
    'subnormal_ab': 200, 'subnormal_c': 200, 'subnormal_output': 100,
    'zero': 40, 'infinity': 30, 'nan': 30,
}
INT_QUOTAS = {'integer_random': 1800, 'integer_boundary': 200}
CASES_PER_FORMAT = len(SEEDS) * sum(FLOAT_QUOTAS.values())
TOTAL_CASES = len(DTYPES) * CASES_PER_FORMAT
SCHEMA = 'dp_stratified_random_v2'


def logical_k(mode):
    return 4 * FORMATS[DTYPES[mode]][5]


def format_directory(mode):
    return Path(mode) / f'K{logical_k(mode)}' / f'random_{CASES_PER_FORMAT}'
