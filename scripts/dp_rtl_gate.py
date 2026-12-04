"""Gate the DP v1 source-snapshot contract using a fresh, complete RTL campaign.

Legacy source SHA fields remain compatible with the RTL branch. DC consumes one
fingerprint of files.f + src/, explicit parameters, and a real regression receipt.
"""
import hashlib
import json
from pathlib import Path
import re
from datetime import datetime
from rtl_gate import contained, read_json, require, rtl_fingerprint

PARAMETERS = {'K_FP16': 16, 'LOCAL_W': 28, 'GLOBAL_W': 40}
DEFAULT_SCOPE = (PARAMETERS['K_FP16'], PARAMETERS['LOCAL_W'], PARAMETERS['GLOBAL_W'])
DP_INTERFACE = {'clock_port': 'clock', 'reset_port': 'rst_n',
                'reset_kind': 'synchronous', 'reset_active': 'low'}
CONFIGS = ((4,27,40), (8,27,40), DEFAULT_SCOPE, (4,28,48), (8,32,64), (16,32,64))

LOWP_PROFILES = ('e64', 'q32e64', 'q32')
# Retired wrappers remain only in frozen snapshots/Git, never in new exports.
RETIRED_PROFILES = ('t8h16q64e128_opt', 'q64')
MIXED_PROFILES = ('t8h16q32e96', 't8h16q32e128', 't8h16q64e128', 't8h16q64e64',
                  't8h16q96e64', 't8h16q128e64',
                  't8h16q32e192', 't8h16q32e256', 't8h16q96e192', 't8h16q128e256')
MIXED_CONFIGS = ((16,27,40), DEFAULT_SCOPE, (16,32,64))

def frontend_top(frontend):
    return 'dp_top' if frontend == 'multi' else 'dp_top_' + frontend

def frontend_list(frontend):
    return 'files.f' if frontend == 'multi' else 'files_' + frontend + '.f'

def frontend_prefix(frontend):
    return 'DP_verilog_' + ('' if frontend == 'multi' else frontend + '_')


def verification_inputs(root):
    paths = []
    for base in ('test', 'src/cmodel'):
        paths += [p for p in (root/base).rglob('*') if p.is_file()
                  and not {'runs', 'results', 'build', '__pycache__'} & set(p.relative_to(root/base).parts)
                  and p.suffix != '.md']
    paths.append(root/'src/cmodel/build/dp_cmodel_cli')
    paths += sorted((root/'src/configs/dp').glob('*.json'))
    paths += [root/'scripts/dp_rtl_gate.py',root/'scripts/rtl_gate.py']
    return sorted(paths)


def payload(export, root):
    manifest = read_json(export/'manifest.json')
    frontend=manifest.get('frontend','multi')
    require(frontend in ('multi','e') + MIXED_PROFILES + LOWP_PROFILES, 'Unknown DP frontend')
    top=frontend_top(frontend)
    require(manifest['export_id'] == export.name and manifest['implementation'] == 'verilog'
            and manifest['top'] == top, 'DP identity mismatch')
    require(manifest.get('interface') == DP_INTERFACE, 'DP clock/reset contract mismatch')
    lines = (root/'src/verilog'/frontend_list(frontend)).read_text().splitlines()
    require(lines[0] == '+incdir+src/verilog/parameter', 'Unexpected DP include path')
    sources = lines[1:]
    require(sources and len(set(sources)) == len(sources)
            and all(s.startswith('src/verilog/') and s.endswith('.v')
                    and '/systemverilog/' not in s for s in sources), 'Invalid pure Verilog source list')
    headers = sorted(str(p.relative_to(root)) for p in (root/'src/verilog/parameter').glob('*.vh'))
    names = sources + headers
    hashes = {n: hashlib.sha256(contained(root,n).read_bytes()).hexdigest() for n in names}
    fp = hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    require(manifest['source_sha256'] == hashes and manifest['source_fingerprint'] == fp
            and export.name == frontend_prefix(frontend)+fp[:16], 'DP source fingerprint mismatch')
    expected_list = ['+incdir+src/src/verilog/parameter'] + ['src/'+s for s in sources]
    require((export/'files.f').read_text().splitlines() == expected_list, 'DP files.f mismatch')
    require({str(p.relative_to(export)) for p in (export/'src').rglob('*') if p.is_file()}
            == {'src/'+n for n in names}, 'Unexpected/missing DP payload')
    for n in names:
        expected = ('// RTL_ID: '+export.name+'\n').encode() + contained(root,n).read_bytes()
        require(contained(export,'src/'+n).read_bytes() == expected, 'Modified DP snapshot: '+n)
    return manifest, rtl_fingerprint(export), [str(export/'src'/n) for n in sources]


def validate_scopes(scopes, root, started, finished, frontend='multi'):
    extended = frontend in MIXED_PROFILES
    lowp = frontend in LOWP_PROFILES
    e=frontend in ('e','e64')
    # v1.8 adds mandatory E-bypass/HiF4-e2/C-subnormal probes. Historical
    # snapshots retain their original evidence contract for power comparisons.
    v18 = frontend == 'multi' and any(r['name']=='directed-v18' for r in scopes)
    if frontend == 'multi' and scopes:
        export_id = scopes[0].get('export_id', '')
        if re.fullmatch(r'DP_verilog_[0-9a-f]{16}', export_id):
            top = root/'hw/rtl'/export_id/'src/src/verilog/top/dp_top.v'
            if top.is_file() and re.search(r'\.BASELINE_V18\s*\(\s*1\s*\)', top.read_text()):
                v18 = True
    required=(6 if e else 10) if lowp else 14 if extended else 10 if e else (18 if v18 else 17)
    require(len(scopes) == required, 'Full DP campaign requires all formats, parameter runs and E directed coverage')
    require(len({r['name'] for r in scopes}) == required, 'Duplicate DP campaign')
    if e:
        require({r['name'] for r in scopes if not r['name'].startswith('mixed-')} ==
                ({'mxfp4_e2m1','nvfp4','hif4'} if lowp else {'mxfp4_e2m1','nvfp4','hif4','directed-e'}), 'Missing E numerical coverage')
    mixed = [r for r in scopes if r['name'].startswith('mixed-')]
    require({(r['k_fp16'],r['local_width'],r['global_width']) for r in mixed} == set(MIXED_CONFIGS if extended or lowp else CONFIGS),
            'Missing parameter/cycle coverage')
    total = 0
    for r in scopes:
        require(r['simulator'] == 'verilator' and r['implementation'] == 'verilog', 'PPA requires linted Verilog campaign')
        require(r.get('frontend','multi')==frontend, 'Campaign frontend mismatch')
        log = contained(root,r['simulation_log'])
        text = log.read_text()
        require(r['result'] in text and not re.search(r'\bFAIL\b|%Error|FATAL',text), 'Missing/failed simulator evidence')
        match = re.fullmatch(r'PASS cycles=(\d+) accepted=(\d+) checked=(\d+) cancelled=(\d+)',r['result'])
        require(match, 'Invalid simulator PASS counters')
        _, accepted, checked, cancelled = map(int,match.groups())
        require(checked > 0 and accepted == checked+cancelled, 'Invalid transaction counts')
        if r in mixed and (extended or lowp):
            require(accepted > 5000 and cancelled > 0 and r['cutpoints_checked'] > (50000 if lowp else 60000),
                    'Incomplete mixed expansion/boundary/reset coverage')
        elif r in mixed:
            require((accepted,checked,cancelled) == ((144,137,7) if e else (528,487,41)) and r['cutpoints_checked'] > 0,
                    'Incomplete mixed-format/reset coverage')
        else:
            require((r['k_fp16'],r['local_width'],r['global_width']) == DEFAULT_SCOPE, 'Wrong default parameters')
            if r['name']=='directed-e':
                require(checked==5288 and accepted==checked and cancelled==0 and r['cutpoints_checked']==1010008,
                        'Incomplete E element/metadata/boundary coverage')
            elif r['name']=='directed-v18':
                require(v18 and checked==5314 and accepted==checked and cancelled==0 and
                        r['cutpoints_checked']==850814,
                        'Incomplete v1.8 E bypass/e2/C-subnormal/anchor coverage')
            else:
                if e or lowp: require(checked==961, 'Incomplete E per-format vectors')
                total += checked
        for key in ('simulation_log','lint_log','compile_log','results_path','input_path','golden_path','schedule_path'):
            p = contained(root,r[key])
            require(p.stat().st_mtime <= finished, 'Campaign artifact changed: '+r[key])
        require(started <= log.stat().st_mtime <= finished, 'Stale simulation log')
        require(not re.search(r'%Error|%Warning', contained(root,r['lint_log']).read_text()), 'RTL lint is not clean')
        for key, digest in (('results_path','output_sha256'),('input_path','input_sha256')):
            require(hashlib.sha256(contained(root,r[key]).read_bytes()).hexdigest() == r[digest], 'Campaign data mismatch')
    require(total == (2883 if e else 6727 if lowp else 10747), 'Missing default-format numerical coverage')
    if lowp:
        expected_names = {'mxfp4_e2m1','nvfp4','hif4'}
        if not e: expected_names |= {'mxfp8_e4m3','mxfp8_e5m2','mxfp6_e2m3','mxfp6_e3m2'}
        require({r['name'] for r in scopes if r not in mixed} == expected_names,
                'Missing low-precision native corpus')
        return
    if extended:
        require({r['name'] for r in scopes if r not in mixed} ==
                {'tf32','fp16','bf16','mxfp8_e4m3','mxfp8_e5m2','mxfp6_e2m3','mxfp6_e3m2',
                 'mxfp4_e2m1','nvfp4','hif4','int8'}, 'Missing native precision data')
        return
    if v18:
        require('directed-v18' in {r['name'] for r in scopes}, 'Missing v1.8 directed campaign')
    require(sum(r['cutpoints_checked'] for r in mixed) == (96916 if e else 244785 if v18 else 231654),
            'Incomplete numerical cutpoint coverage')


def verify_dp_export(export_id, root):
    require(re.fullmatch(r'DP_verilog_(?:(?:e|e64|q32e64|t8h16q32e96|t8h16q32e128|t8h16q32e192|t8h16q32e256|t8h16q64e128(?:_opt)?|t8h16q64e64|t8h16q96e192|t8h16q128e256)_)?[0-9a-f]{16}',export_id), 'Invalid DP export ID')
    export = contained(root/'hw/rtl',export_id)
    m, fp, sources = payload(export,root)
    frontend=m.get('frontend','multi')
    require(m.get('status') == 'passed' and m.get('ppa_eligible') is True, 'DP has no backend-eligible regression')
    require(m.get('rtl_fingerprint') == fp, 'DP RTL directory fingerprint mismatch')
    receipt_path = contained(root,m['verification']['path'])
    require(root/'test/runs/verilog' in receipt_path.parents, 'Wrong DP evidence location')
    e = read_json(receipt_path)
    require(e['export_id'] == export_id and e['rtl_fingerprint'] == fp
            and e['status'] == 'passed' and e['method'] == 'verilog_testbench'
            and e['numerical_pass'] is True and e['protocol_pass'] is True, 'Invalid DP verification receipt')
    require(e['parameters'] == PARAMETERS and e['latency'] == 8 and e['ii'] == 1
            and e['phase'] == 'all' and e['seeds'] == [20271105]
            and e.get('frontend','multi')==frontend, 'Wrong DP validated scope')
    require(e['simulator']['version'] and e['command'], 'Missing simulator provenance')
    started = datetime.fromisoformat(e['started_utc']).timestamp()
    finished = datetime.fromisoformat(e['finished_utc']).timestamp()
    require(started <= finished, 'Invalid verification times')
    paths = verification_inputs(root)
    binary_time = (root/'src/cmodel/build/dp_cmodel_cli').stat().st_mtime
    require(all(p.stat().st_mtime <= binary_time for p in paths
                if root/'src/cmodel' in p.parents and p.suffix in ('.cpp', '.hpp', '.h')),
            'CModel binary is older than its sources; rebuild and rerun')
    require(e['inputs'] == [str(p.relative_to(root)) for p in paths], 'Verification inputs changed')
    for p in paths:
        require(p.stat().st_mtime <= started, 'Verification input changed; rerun: '+str(p.relative_to(root)))
    validate_scopes(e['scopes'],root,started,finished,frontend)
    require(all(r['export_id'] == export_id for r in e['scopes']), 'Campaign export mismatch')
    return dict(export_id=export_id,top=m['top'],frontend=frontend,export_dir=str(export),rtl_fingerprint=fp,
                sources=sources,include_dirs=[str(export/'src/src/verilog/parameter')],
                language='verilog',parameters=PARAMETERS,verification_id=e['verification_id'],
                clock_port=DP_INTERFACE['clock_port'])


def _check_frozen_snapshot_integrity(export_dir):
    manifest = read_json(contained(export_dir, 'manifest.json'))
    exported = manifest.get('exported_sha256')
    require(isinstance(exported, dict) and exported, 'Missing exported_sha256 in snapshot manifest')
    for rel, digest in exported.items():
        path = contained(export_dir, rel)
        require(hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                'Modified frozen snapshot file: ' + rel)
    actual = {p.relative_to(export_dir).as_posix() for p in (export_dir / 'src').rglob('*') if p.is_file()}
    require(actual == set(exported), 'Unexpected/missing files in frozen snapshot src/')
    filelist = (export_dir / 'files.f').read_text(encoding='utf-8').splitlines()
    require(filelist and filelist[0] == '+incdir+src/src/verilog/parameter',
            'Unexpected include directive in frozen files.f')
    source_list = filelist[1:]
    require(source_list and len(source_list) == len(set(source_list)) and
            set(source_list) == {rel for rel in exported if rel.endswith('.v')},
            'Frozen files.f does not match indexed Verilog sources')
    require(manifest.get('export_id') == export_dir.name and
            manifest.get('interface') == DP_INTERFACE, 'Invalid frozen manifest or interface')
    sources = [str(contained(export_dir, rel)) for rel in source_list]
    return manifest, rtl_fingerprint(export_dir), sources


def verify_v2_dp_export(verify_run_dir, profile=None, root=None, top_mode='wrapper', frozen_export=None):
    """Verify a v2.0 unified dp_top Verilator run (test/runs/dp_top_eval/...) and return DC gate info."""
    root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    verify_dir = Path(verify_run_dir)
    if not verify_dir.is_absolute():
        verify_dir = (root / verify_dir).resolve()
    else:
        verify_dir = verify_dir.resolve()
    require(root / 'test/runs/dp_top_eval' in verify_dir.parents,
            'Verification run must be in test/runs/dp_top_eval')
    summary_path = verify_dir / 'summary.json'
    require(summary_path.is_file(), 'Missing v2.0 verification summary.json: ' + str(summary_path))
    summary = read_json(summary_path)
    meta_path = contained(verify_dir, 'run_meta.json')
    meta = read_json(meta_path)

    sys_path_added = str(root / 'test')
    import sys as _sys
    if sys_path_added not in _sys.path:
        _sys.path.insert(0, sys_path_added)
    from dp_top_eval.registry import (RATIO_PROFILES, profile_native_groups, profile_native_k,
                                      profile_supported_formats, validate_dp_top_widths)
    from dp_top_eval.snapshot import freeze

    # Resolve profile from summary (v3/v4) or CLI
    summary_profile = summary.get('profile')
    if not summary_profile:
        dut_name = ((summary.get('mpfr_verdict') or {}).get('dut_name') or
                    (summary.get('b200_verdict') or {}).get('dut_name') or '')
        m_prof = re.fullmatch(r'dp_top_([A-Za-z0-9_]+)_L\d+_G\d+', dut_name)
        if m_prof:
            summary_profile = m_prof.group(1)
    resolved_profile = profile or summary_profile
    require(resolved_profile, 'Missing profile name in verification summary or CLI')
    if summary_profile:
        require(summary_profile == resolved_profile,
                f'Profile mismatch: CLI={resolved_profile} vs verify_run={summary_profile}')

    ratio = summary.get('ratio')
    if ratio:
        nb = int(ratio['num_base_groups'])
        nqe = int(ratio['num_qe_groups'])
        nq = int(ratio['num_q_groups'])
        ne = int(ratio['num_e_groups'])
        enable_int8 = int(ratio.get('enable_int8', 1 if nb > 0 else 0))
    else:
        require(resolved_profile in RATIO_PROFILES, 'Unknown profile without explicit ratio in summary: ' + str(resolved_profile))
        nb, nqe, nq, ne = RATIO_PROFILES[resolved_profile]
        enable_int8 = 1 if nb > 0 else 0
    if resolved_profile in RATIO_PROFILES:
        require((nb, nqe, nq, ne) == RATIO_PROFILES[resolved_profile],
                f'Ratio tuple {(nb, nqe, nq, ne)} differs from registry for {resolved_profile}')

    local_w = int(summary['local_w'])
    global_w = int(summary['global_w'])
    require(validate_dp_top_widths(local_w, global_w)[0] and
            all(0 <= groups <= 16 for groups in (nb, nqe, nq, ne)) and
            1 <= nb + nqe + nq + ne <= 16 and enable_int8 in (0, 1), 'Invalid DP configuration')
    total_groups = nb + nqe + nq + ne
    core_export_id = summary['export_id']
    require(re.fullmatch(r'DP_verilog_[0-9a-f]{16}', core_export_id),
            'Unexpected v2.0 core export_id: ' + str(core_export_id))
    core_export_dir = contained(root / 'hw/rtl', core_export_id)
    core_manifest, core_fp, core_sources = _check_frozen_snapshot_integrity(core_export_dir)
    require(meta['simulator']['name'] == 'verilator' and meta['simulator']['version'] and meta['command'] and
            meta['rtl']['top'] == 'dp_top' and meta['rtl']['export_id'] == core_export_id and
            meta['rtl']['local_w'] == local_w and meta['rtl']['global_w'] == global_w,
            'Verilator metadata differs from the requested design')
    require(meta['dataset']['max_cases'] == 0 and
            Path(meta['dataset']['dir']).name == 'dataset_power_multik_v1',
            'EDA requires the complete native-K power multik regression')
    if frozen_export is None:
        _, current_fp, _ = payload(core_export_dir, root)
        require(core_fp == current_fp, 'Regression must use the current dp_top source')
    require(summary.get('all_protocol_pass') is True, 'Verification run failed protocol check')

    # Verify all supported formats ran and passed with exact group count & >= 1024 cases
    expected_formats = set(profile_supported_formats(nb, nqe, nq, ne, enable_int8))
    ran_formats = summary.get('results') or {}
    missing = expected_formats - set(ran_formats)
    require(not missing, 'Verification run missing supported formats: ' + ', '.join(sorted(missing)))
    for fmt in sorted(expected_formats):
        entry = ran_formats[fmt]
        require(entry.get('protocol_pass') is True, f'Verification format failed protocol: {fmt}')
        require(int(entry.get('n_cases', 0)) >= 1024, f'Insufficient verified cases for {fmt}')
        require(int(entry['total_groups']) == total_groups,
                f'Total groups mismatch in {fmt}: {entry.get("total_groups")} vs {total_groups}')
        exp_ag = profile_native_groups(fmt, nb, nqe, nq, ne)
        require(entry['dataset_groups'] == exp_ag and
                entry['k_elems'] == profile_native_k(fmt, nb, nqe, nq, ne),
                f'Native groups or K mismatch in {fmt}')
        dut_out = contained(verify_dir, f'outputs/{fmt}/dut_out.bin')
        require(dut_out.stat().st_size == entry['n_cases'] * 4 and
                hashlib.sha256(dut_out.read_bytes()).hexdigest() == entry['output_sha256'],
                f'Verilator output differs from the verification summary: {fmt}')

    eval_mpfr = summary.get('mpfr_verdict')
    require(eval_mpfr and eval_mpfr.get('all_int_exact') is True and eval_mpfr.get('all_special_pass') is True,
            'Native-K MPFR INT32 exactness and special values are required')

    # Resolve DC top & immutable frozen snapshot
    archived_wrapper = resolved_profile in RETIRED_PROFILES
    require(not archived_wrapper or frozen_export is not None, 'Retired DP profile requires its frozen export')
    use_wrapper = (top_mode == 'wrapper' and resolved_profile != 't8h16q32e64'
                   and (resolved_profile in RATIO_PROFILES or archived_wrapper))
    if use_wrapper:
        top = f'dp_top_{resolved_profile}'
        if frozen_export is None:
            wrapper_dir = freeze('verilog', resolved_profile, diagnostic=True)
        else:
            wrapper_dir = contained(root / 'hw/rtl', frozen_export)
        wrap_manifest, wrap_fp, wrap_sources = _check_frozen_snapshot_integrity(wrapper_dir)
        # Prove every core source in wrapper snapshot is byte-for-byte identical to verified core snapshot
        for rel, core_sha in core_manifest['source_sha256'].items():
            require(wrap_manifest['source_sha256'].get(rel) == core_sha,
                    f'Wrapper snapshot core file drifted from verified snapshot: {rel}')
        # Verify thin wrapper binds exact ratio tuple
        wrapper_src = (wrapper_dir / f'src/src/verilog/top/{top}.v').read_text(encoding='utf-8')
        for pname, expected_val in (('NUM_BASE_GROUPS', nb), ('NUM_QE_GROUPS', nqe),
                                    ('NUM_Q_GROUPS', nq), ('NUM_E_GROUPS', ne)):
            m_val = re.search(rf'\.{pname}\s*\(\s*(\d+)\s*\)', wrapper_src)
            require(m_val and int(m_val.group(1)) == expected_val,
                    f'Wrapper {top}.v parameter {pname} mismatch')
        for width in ('LOCAL_W', 'GLOBAL_W'):
            require(re.search(rf'\.{width}\s*\(\s*{width}\s*\)', wrapper_src),
                    f'Wrapper {top}.v does not forward {width}')
        explicit_int8 = re.search(r'\.ENABLE_INT8\s*\(\s*(\d+)\s*\)', wrapper_src)
        require((int(explicit_int8[1]) if explicit_int8 else int(nb > 0)) == enable_int8,
                f'Wrapper {top}.v ENABLE_INT8 mismatch')
        export_id = wrapper_dir.name
        export_dir = wrapper_dir
        rtl_fp = wrap_fp
        sources = wrap_sources
        parameters = {'LOCAL_W': local_w, 'GLOBAL_W': global_w}
    else:
        top = 'dp_top'
        export_id = core_export_id
        export_dir = core_export_dir
        rtl_fp = core_fp
        sources = core_sources
        parameters = {
            'NUM_BASE_GROUPS': nb,
            'NUM_QE_GROUPS': nqe,
            'NUM_Q_GROUPS': nq,
            'NUM_E_GROUPS': ne,
            'ENABLE_INT8': enable_int8,
            'LOCAL_W': local_w,
            'GLOBAL_W': global_w,
        }

    require(frozen_export is None or frozen_export == export_id, 'Frozen export does not match the verification run')
    return {
        'gate_mode': 'v2_dp_top_eval',
        'profile': resolved_profile,
        'ratio': {
            'num_base_groups': nb,
            'num_qe_groups': nqe,
            'num_q_groups': nq,
            'num_e_groups': ne,
            'enable_int8': enable_int8,
            'total_groups': nb + nqe + nq + ne,
            'hif4_groups': nb + nqe + ne,
        },
        'top_mode': top_mode,
        'top': top,
        'export_id': export_id,
        'core_export_id': core_export_id,
        'export_dir': str(export_dir),
        'rtl_fingerprint': rtl_fp,
        'sources': sources,
        'include_dirs': [str(export_dir / 'src/src/verilog/parameter')],
        'language': 'verilog',
        'parameters': parameters,
        'verify_run': str(verify_dir.relative_to(root)),
        'verification_sha256': hashlib.sha256(summary_path.read_bytes() + meta_path.read_bytes()).hexdigest(),
        'clock_port': DP_INTERFACE['clock_port'],
    }
