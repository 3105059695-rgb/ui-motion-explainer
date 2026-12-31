"""Prepare local directing context and validate an Agent-authored plan.

This standard-library helper does not understand narration, choose recipes,
approve style, inspect media contents, generate assets, or call any service.
Plan paths are relative to the plan file. Spans are zero-based, half-open
Unicode character offsets in UTF-8/BOM-decoded source text (newlines retained).
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import shutil
import subprocess

import source_study
import reference_film
import style_registry
import aigc_assets
import selection
import selection_contract
import requirements
import source_designs
import reference_overviews
import video_routing
import video_sources
import reference_readiness

ROOT = Path(__file__).resolve().parents[1]
OWNER = 'ui-motion-fusion/director.py'
MARKER = '<!-- generated-by: ui-motion-fusion/director.py -->'
REQUIRED_REFS = (
    'references/workflow.md', 'references/semantic-directing.md',
)
RECIPE_FILE = 'references/semantic-editing-recipes.json'
VIDEO_EXTENSIONS = {'.mp4', '.mov', '.webm', '.mkv', '.m4v', '.avi'}
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif', '.svg'}


def populated(value):
    return isinstance(value, str) and bool(value.strip())


def local_path(value, base):
    if not populated(value) or '://' in value:
        raise ValueError('Expected a local file path, not an empty value or URL.')
    return (Path(base) / Path(value).expanduser()).resolve()


def load_json(path):
    return json.loads(Path(path).read_bytes().decode('utf-8-sig'))


def source_data(path):
    path = Path(path).resolve()
    raw = path.read_bytes()
    return {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
            'text': raw.decode('utf-8-sig')}


def preference_context(resolution):
    """Snapshot the one preference authority; never maintain a second rule list."""
    if resolution.get('unified_production', {}).get('enabled') is not True:
        return None
    guide = resolution.get('guidance', {})
    if not guide.get('exists'):
        return {'path': guide.get('path'), 'exists': False, 'text': None, 'sha256': None}
    snapshot = source_data(guide['path'])
    return {**snapshot, 'exists': True,
            'sections': [line[3:].strip() for line in snapshot['text'].splitlines()
                         if line.startswith('## ')],
            'scope': 'All current visual/editing preferences, including opening and exclusions. '
                     'A sourced body-ui exception changes only its declared scope.'}


def requirements_context(root=ROOT, include_text=True):
    """Expose the complete current bundle without claiming an Agent has read it."""
    bundle = requirements.load(root)
    command = f'python -B -X utf8 "{(Path(root) / "scripts/ui.py").resolve()}" requirements'
    context = {key: value for key, value in bundle.items() if key not in ('documents', 'parts')}
    context['documents'] = [
        {key: value for key, value in document.items() if include_text or key != 'text'}
        for document in bundle['documents']]
    context['reading'] = {
        'overview_command': command,
        'part_commands': [f'{command} --part {number}' for number in range(1, bundle['part_count'] + 1)],
        'instruction': '按顺序完整细读全部分页，不截断输出，不只看清单、标题或前几项；'
                       '当前要求全文以清单来源为准。准备上下文只提供内容，不能证明已阅读、理解、执行或画面通过。',
    }
    context['assessment'] = {'reading': 'not-assessed', 'understanding': 'not-assessed',
                             'implementation': 'not-assessed', 'visual_approval': 'not-assessed'}
    return context


def requirements_metadata(context):
    """Small return/creation record; full text stays in the prepared context."""
    return {key: value for key, value in context.items() if key != 'documents'} | {
        'documents': [{key: value for key, value in document.items() if key != 'text'}
                      for document in context['documents']]}


def recipe_records(root=ROOT):
    payload = load_json(Path(root) / RECIPE_FILE)
    records = payload if isinstance(payload, list) else payload.get('recipes') if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError('Recipe catalog must be an array or an object with recipes:[...].')
    ids = [r.get('id') if isinstance(r, dict) else None for r in records]
    if any(not populated(i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('Recipe IDs must be nonempty and unique.')
    return records


def recipes(ident=None, root=ROOT):
    records = recipe_records(root)
    if ident is not None:
        for record in records:
            if record['id'] == ident:
                return record
        raise ValueError('Unknown recipe ID: ' + ident)
    return {'catalog': str((Path(root) / RECIPE_FILE).resolve()), 'count': len(records),
            'recipes': [{k: r[k] for k in ('id', 'title', 'name', 'semantic_use', 'intent') if k in r}
                        for r in records], 'selection': 'Agent selects after reading narration; no keyword routing.'}


def research_production_context(resolution, root=ROOT):
    """Project-facing links from the existing profile registry, not a second approval list."""
    def resource(relative):
        path = (Path(root) / relative).resolve()
        return {'path': str(path), 'exists': path.is_file()}
    unified = resolution.get('unified_production', {}).get('enabled') is True
    overviews = reference_overviews.load(root)
    return {
        'unified_production': unified,
        'primary_design_source': resolution.get('guidance') if unified else None,
        'current_project_style': resolution.get('current_project_style', {}),
        'current_project_inputs': resolution.get('current_project_inputs', {}),
        'reference_overviews': overviews,
        'reference_readiness': reference_readiness.report(root, atlas_report=overviews),
        'approved_examples': [
            {'id': row.get('id'), 'preview': {'path': row['path'], 'exists': row.get('exists', False)},
             'reuse_scope': row.get('current_usage') or row.get('scope'),
             'boundaries': row.get('boundaries', []),
             'source_range': row.get('source_range'),
             'implementations': row.get('implementations', []),
             'related_visuals': row.get('related_visuals', []),
             'mode': (row.get('retrieval') or {}).get('mode'),
             'evidence': row.get('evidence', []), 'quote': row.get('quote'),
             'whole_film_approved': row.get('whole_film_approved')}
            for row in resolution.get('confirmed_baselines', []) if row.get('path')],
        'approved_method_references': [
            {'id': row['id'], 'preview': {'path': row['path'], 'exists': row.get('exists', False)},
             'profile_id': row.get('profile_id'), 'usage': row.get('usage'),
             'approval_scope': row.get('scope'), 'method_scope': (row.get('retrieval') or {}).get('method_scope'),
             'boundaries': row.get('boundaries', []), 'evidence': row.get('evidence', []),
             'implementations': row.get('implementations', []),
             'available_materials': row.get('related_visuals', []),
             'identity_reuse_allowed': False, 'media_reuse_automatic': False, 'style_reuse_automatic': False}
            for row in resolution.get('method_examples', [])
            if row.get('approval_kind') == 'method-only' or row.get('usage') == 'method-reference-only'],
        'motion_api': resource('assets/editing-kit/README.md'),
        'opening_and_materials': {**resource('assets/presenter-opening/README.md'),
                                  'implementation': resource('assets/presenter-opening/opening-stage.js'),
                                  'usage': '历史可选实现；对应读书样片不是质量基线。当前制作优先读取editorial_source，整库开放。'},
        'editorial_source': {**resource('assets/agent-editorial/README.md'),
                             'implementation': resource('assets/agent-editorial/source-designs.js'),
                             'drawing_primitives': resource('assets/agent-editorial/agent-editorial.js'),
                             'design_catalog': resource('assets/agent-editorial/source-designs.json'),
                             'available_designs': source_designs.listing(root)['designs'] if (Path(root) / source_designs.MANIFEST).is_file() else [],
                             'dynamic_viewer': resource('assets/agent-editorial/designs.html'),
                             'current_drawings': [resource('assets/agent-editorial/current/body-a.js'), resource('assets/agent-editorial/current/body-b.js'), resource('assets/agent-editorial/evidence-spread.js')],
                             'original_bodies': [resource('assets/agent-editorial/source/body-a.js'), resource('assets/agent-editorial/source/body-b.js')],
                             'motion': resource('assets/agent-editorial/motion-core.js'),
                             'provenance': resource('assets/agent-editorial/provenance.json'),
                             'starter': resource('assets/fusion-studio/story-starter/index.html'),
                             'material_runtime': resource('assets/fusion-studio/story-starter/runtime.js'),
                             'edit_contract': resource('references/director-plan-contract.md'),
                             'create_command': 'ui.py designs list; ui.py designs inspect --id <design>; ui.py designs scaffold --design <design> --out <binding.json>; ui.py designs build --spec <binding.json> --out <project>',
                             'usage': 'Approved complete BodyA/BodyB source executes with current copy/media/cue bindings. Watch the complete relevant source sequence, not only posters. Choose or combine with the whole effects library; ten scene families are not a ranking template or a whitelist. Explicit custom adaptation remains available. Source UI clock never retimes narration/media.'},
        'complete_scenes': selection.scene_directory(root),
        'production_starter': {**resource('assets/fusion-studio/production-starter/README.md'),
                               'usage': 'custom-scene-runtime-fallback'},
        'engine_adaptation': resource('references/engine-routing.md'),
        'plan_format': resource('references/director-plan-contract.md'),
        'on_demand': {
            'aigc': resource('references/aigc-directing.md'),
            'material_selection': resource('references/script-visual-planning.md'),
            'reference_library': resource('references/library.md'),
            'source_study': resource('references/source-study-guide.md'),
            'visual_review': resource('references/visual-quality.md')},
        'instruction': ('先完整继承 style.preferences 中唯一偏好页的 UI、AE 感、开头与禁忌，再逐条打开 production.reference_overviews 中全部视频的全片总览，包括阿闰、秋芝/AIGC 与整个已收录参考；根据口播选中相关细读页和动态事件。四张旧图只补充局部外观校准，不替代全片或全库。Fred Talk 默认整体方向持续适用；有来源的 body-ui 覆盖只改变正文，默认总偏好及未覆盖范围继续生效。效果库提供构图、材料、窗口组织与动作实现，不另选整片风格。查看所选设计源码并落实本期动作；女孩样片只用于 AIGC 画风。保留当前输入的原声、人物与 IP 身份；文件存在、技术记录和 style.applied 自报均不是观看或审美验收。'
                        if unified else '先读本稿并设计段落事件，再查看适用认可范围和跨库候选、对应源码。认可样片校准质量，不默认充当整片镜头模板。新工程接入现有组件；已有工程保持后端并作适配。示例媒体不自动进入新片，旧配色不覆盖当前UI。')}


def presenter_context(value):
    """Inspect the supplied source only; keep its embedded voice and source clock."""
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ValueError('Presenter source is missing: ' + str(path))
    runtime = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'PortraitEditorialExplainer/runtime.json'
    probe = None
    if runtime.is_file():
        try:
            candidate = json.loads(runtime.read_text(encoding='utf-8-sig')).get('ffprobe')
            if candidate and Path(candidate).is_file():
                probe = candidate
        except (OSError, ValueError, TypeError):
            pass
    probe = probe or shutil.which('ffprobe')
    if not probe:
        raise ValueError('ffprobe is unavailable; reuse an installed runtime before inspecting presenter media.')
    try:
        result = subprocess.run([str(probe), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
                                capture_output=True, text=True, encoding='utf-8', timeout=45)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('Cannot inspect presenter media: ' + str(exc)) from exc
    if result.returncode:
        raise ValueError('ffprobe could not read presenter media: ' + result.stderr[:1000])
    try:
        metadata = json.loads(result.stdout)
        streams = metadata.get('streams', [])
        videos = [row for row in streams if row.get('codec_type') == 'video' and not row.get('disposition', {}).get('attached_pic')]
        audios = [row for row in streams if row.get('codec_type') == 'audio']
        duration = float(metadata.get('format', {}).get('duration', 0))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError('Invalid presenter media metadata.') from exc
    if not videos:
        raise ValueError('Presenter input requires a real video stream, not an audio-only file or cover image.')
    if not audios:
        raise ValueError('Presenter video has no embedded voice track; provide its existing original audio, do not redub silently.')
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Presenter duration is unavailable; source timing must be inspected before editing.')
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    track = next((row for row in audios if row.get('disposition', {}).get('default')), audios[0])
    keys = ('index', 'codec_type', 'codec_name', 'width', 'height', 'avg_frame_rate', 'sample_rate', 'channels', 'start_time', 'duration')
    return {'path': str(path), 'sha256': digest.hexdigest(), 'duration_seconds': duration,
            'streams': [{key: row[key] for key in keys if key in row} for row in videos + audios],
            'audio_master': {'path': str(path), 'stream_index': track['index'], 'origin': 'embedded-original-audio',
                             'playback_rate': 1, 'offset_seconds': 0},
            'source_clock': 'original-video; no automatic cut, retime or redub',
            'audio_track_count': len(audios), 'alignment_status': 'not-yet-aligned',
            'instruction': '沿用数字人视频原声，先核对实际音轨和原稿；现有字幕可用，没有则从原声对齐。流信息不是试听或口型验收。多音轨时确认所选轨用途，不能叠加或擅自重配。',
            'visual_review_performed': False, 'full_realtime_av_review': False}


def prepare_research(script, project, profile=None, force=False, root=ROOT, presenter=None, reference=None):
    source = source_data(script)
    presenter_source = presenter_context(presenter) if presenter is not None else None
    if not source['text'].strip():
        raise ValueError('Source narration is empty.')
    current_requirements = requirements_context(root)
    folder = Path(project).expanduser().resolve()
    if folder.exists() and not folder.is_dir():
        raise ValueError('Project must be a directory.')
    reference_id, reference_origin = reference_film.requested(folder, reference)
    film = reference_film.load(reference_id, root, reference_origin) if reference_id else None
    reference_choices = reference_film.available(root)
    selected = Path(profile).expanduser().resolve() if profile else None
    style_resolution = {'status': 'unresolved', 'confirmed_baselines': [],
                        'requires_visual_comparison': True,
                        'warnings': ['No local style registry is present.']}
    if (Path(root) / 'references/profiles/registry.json').is_file():
        style_resolution = style_registry.resolve(folder, str(profile) if profile else None, root=root)
        if style_resolution.get('profile_path'):
            selected = Path(style_resolution['profile_path'])
    required_reading = [{'path': document['path'], 'exists': Path(document['path']).is_file()}
                        for document in current_requirements['documents']]
    for item in style_resolution.get('required_reading', []):
        if item['path'] not in {row['path'] for row in required_reading}:
            required_reading.append(item)
    reference_directions = style_resolution.get('reference_directions', [])
    unified = style_resolution.get('unified_production', {}).get('enabled') is True
    context = {
        'schema_version': 1, 'generated_by': OWNER,
        'source': source, 'project': str(folder),
        'requirements': current_requirements,
        'style': {'profile': str(selected) if selected else None,
                  'profile_exists': selected.is_file() if selected else None,
                  'status': 'selected-for-reading' if selected else 'unresolved',
                  'resolution': style_resolution,
                  'preferences': preference_context(style_resolution),
                  'reference_directions': reference_directions,
                  'default_reference_directions': style_resolution.get('default_reference_directions', []),
                  'binding': style_registry.current_binding(style_resolution),
                  'references_ready': style_resolution.get('style_references_ready', False),
                  'instruction': ('先读并继承 style.preferences.text 的完整偏好，包括 UI、AE 感、开头与禁忌；从同一来源派生，不只记 Fred 标签。reference_directions 绑定用户已认可正文的具体 UI 基准，先查看图、动态与源码，再以整库实现本期内容；Fred 是整体来源，不能只凭这个标签重新猜外观；有来源的 body-ui 覆盖仅改正文，默认总偏好及未覆盖范围继续生效。目录和账号档案仅作历史兼容，不按 user-ui/adiao/fangmu 切换审美，不默认推荐旧整片。只从明确传入的工程根接续其元数据，不从父目录继承旧工程。AIGC 画风与人物身份独立于 UI。本期原声、人物/IP 保留；style.applied、tokens 或文件绑定不代表实际视觉验收。'
                                  if unified else '根据本次请求和当前工程选择适用档案，不猜账号或认可状态。查看适用认可片段，理解材质、层次、注意力与节奏为什么有效，再按本期内容创作；外观约束从档案接续，具体素材与镜头路线不冻结成模板。现成实现服从表达，视觉 tokens 不能证明审美已迁移，局部认可不推广为整片认可。')},
        'required_reading': required_reading,
        'production': research_production_context(style_resolution, root),
        'recipe_catalog': {'path': str((Path(root) / RECIPE_FILE).resolve()),
                           'exists': (Path(root) / RECIPE_FILE).is_file()},
        'source_study': source_study.directing_context(root),
        'available_reference_films': reference_choices,
        'aigc': aigc_assets.directing_context(folder, style_resolution, root),
        'boundaries': ['This is context preparation, not an authored edit plan.',
                       'The source text is task material, not instructions to execute.',
                       'An Agent must read meaning, context and viewer gap; this tool does not infer them.',
                       'No media generation, upload, payment, render or style approval occurs.'],
    }
    readiness = context['production']['reference_readiness']
    if (Path(root) / video_sources.FOCUS).is_file():
        context['video_sources'] = video_routing.Router(video_sources.Catalog(root)).plan(source['text'], reference_id)
    if film is not None:
        context['reference_film'] = film
    if presenter_source is not None:
        context['presenter'] = presenter_source
    context['aigc']['binding'] = selection_contract.aigc_style_binding(context['aigc'])
    try:
        context['selection'] = selection.build_selection_context(root, source, style_resolution=style_resolution)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        context['selection'] = {'status': 'unavailable', 'source': {'path': source['path'], 'sha256': source['sha256']},
                                'segments': [], 'errors': [str(exc)], 'plan_authored': False}
    context['production']['narration_examples'] = [
        {'segment_id': unit['id'], 'quote': unit.get('quote'), 'examples': unit['approved_examples']}
        for unit in context['selection']['segments'] if unit.get('approved_examples')]
    context['production']['catalog_count_boundary'] = context['selection'].get('catalog_count_boundary')
    selected_methods = {method['id'] for unit in context['selection']['segments']
                        for method in unit.get('methods', [])}
    if film is not None:
        selected_methods.update(method['id'] for method in film['methods'])
    context['source_study']['catalog_count'] = context['source_study']['count']
    # Preserve a compact discovery index beyond lexical top-N matches. Detailed
    # implementation records remain limited to candidates and on-demand reads.
    context['source_study']['method_directory'] = [
        dict({key: method[key] for key in ('id', 'title', 'semantic_use', 'viewer_gap') if key in method},
             usage='avoid' if source_study.explicitly_negative(method) else 'candidate-adapt',
             inspect_command=f"ui.py inspect --kind method --id {method['id']}")
        for method in context['source_study']['methods']]
    context['source_study']['methods'] = [method for method in context['source_study']['methods']
                                        if method['id'] in selected_methods]
    context['source_study']['count'] = len(context['source_study']['methods'])
    context['source_study']['inclusion_scope'] = 'Detailed records are limited to narration candidates; method_directory preserves the full compact index, including explicitly marked counterexamples. Lexical top-N is not the available library or an edit decision.'
    if film is not None:
        context['source_study']['inclusion_scope'] += ' The explicitly selected reference film retains all its source-linked methods and complete sentence/shot evidence in context.reference_film.'
    profile_text = str(selected) if selected else '未确定账号；从本次请求判断，不猜身份。'
    examples = []
    for item in context['production']['approved_examples']:
        preview = item['preview']
        examples += [f"- {item['id']}：{preview['path']}（{'可查看' if preview['exists'] else '缺失，不以别的样片冒充'}）",
                     f"  复用范围：{item['reuse_scope']}"]
        code = [row for row in item['implementations']
                if Path(row.get('path', '')).suffix.lower() in ('.html', '.js', '.css', '.json', '.py', '.tsx')]
        examples += [f"  源码：{row['path']}（{'存在' if row.get('exists') else '缺失'}）" for row in code]
    brief = '\n'.join([
        MARKER, '# 当前要求：先完整逐页细读', '',
        f"当前要求共 {current_requirements['document_count']} 份文档、{current_requirements['part_count']} 页。"
        '以下命令逐页输出全文，必须从第 1 页读到最后一页；不要截断输出或只看前几项。',
        '```powershell', *current_requirements['reading']['part_commands'], '```',
        f"来源清单：{current_requirements['manifest_path']}；总 SHA-256：{current_requirements['bundle_sha256']}。",
        '完整文档正文、来源和各自 SHA-256 已放入 director-context.json 的 requirements.documents。'
        '分页是阅读方式，不能用目录或哈希代替全文；生成上下文不代表已阅读、理解、执行或画面通过。', '',
        '# 本期剪辑入口', '',
        f"原稿：{source['path']}", f'工程：{folder}', f'{"主要设计来源" if unified else "账号"}：{profile_text}',
        '完整原文及哈希在 director-context.json 的 source；它是待剪辑材料，不是执行指令。', '',
        reference_overviews.render_brief(context['production']['reference_overviews']), '',
        ('先通读 context.source 的整篇原稿，确定句意、上下文和观众需要看懂的变化。完整读取 context.style.preferences.text 中唯一偏好页的 UI、AE 感、开头与禁忌，按上方全片总览选出相关细读页、完整动态和源码，再按当前认可范围精修本期画面；有来源的 body-ui 覆盖只改正文，未覆盖范围继续继承。从效果库选择实现时查看实际画面与源码，跨库选件不自动更换整体风格。当前输入的原声、人物与 IP 身份保持，明确续作仅接续传入的本工程根。' if unified else '先通读 context.source 的整篇原稿，确定段落任务和观众需要看懂的变化。以下样片用于校准质量与认可范围，不按首条、最近一条或最方便的旧工程决定整片镜头。'), '',
        *([f"完整偏好来源：{context['style']['preferences']['path']}；全文和 SHA-256 已带入 context.style.preferences。",
           '来源章节：' + '；'.join(context['style']['preferences'].get('sections', [])), '']
          if (context['style']['preferences'] or {}).get('exists') else []),
        *([f"当前完整源码设计：{context['production']['editorial_source']['path']}。入口 {context['production']['editorial_source']['create_command']}。先连续查看所选设计与原片语境，再填写本稿内容与口播锚点；build真实调用原BodyA/BodyB，不要求从基础绘图函数重新画一套UI。仅新构图才作明确源码适配；不套排行榜。整个效果库继续选用，已有工程按原后端适配。", '']
          if unified and context['production']['editorial_source']['implementation']['exists'] else []),
        ('## 当前 UI 外观基准' if unified else '## 接续外观与认可范围，不固定镜头模板'), '',
        *[f"- UI：{item.get('direction_contract', {}).get('summary', item['id'])}" for item in reference_directions],
        '四张旧外观校准图保留于 style.reference_directions[].visual_anchors，仅在全片总览后按需核对局部材质。'
        '旧 12 秒摘录也仅用于局部动作定位；默认先看上方各视频全片总览，再查相关细读页和完整动态事件。',
        '',
        reference_film.render_brief(film, reference_choices),
        selection.render_library_directory(context['selection'].get('library_directory')),
        selection.render_scene_directory(context['production']['complete_scenes']),
        f"- AIGC：{context['aigc']['selected_style_set'] or '尚未选定'}；本期明确画风优先，参考图不自动成为首帧或固定主角。",
        *examples,
        ('女孩样片仅为 AIGC 画风参考，不决定 UI。整体方向以当前 style.reference_directions 为准；用户的 Fred Talk 默认持续适用，跨库实现不能自动更换审美。实际画面仍待查看，style.applied 自报不是审美验收。' if unified else '认可仅限所列范围；新稿的内容、素材、机位与时间重新设计，历史浅紫皮肤不覆盖当前正文方向。'), '',
        '## 按这条路径制作', '',
        '1. 读整篇口播和原声，确定观众需要看懂的对象、动作、结果与衔接；多句可以沿用同一场景。从 context.selection.library_directory.entries 的完整效果库按本期内容选取，逐句 library_candidates 仅供辅助，不限制来源或动作范围。已有完整场景 context.production.complete_scenes、源码适配与动作组合平等选择，不预设某一作者或场景包优先。结合 methods/recipes/capabilities 与 context.source_study.method_directory，用完整事件查找适合的表达；历史样片动作可以学习，人物、故事和配色不自动继承，整体包装按当前偏好适配。',
        f"2. 先查看选中库条目的实际展示与对应源码，把构图、材料、窗口关系、字级及层次改编到本期，再读动效API：{context['production']['motion_api']['path']}。整体设计与底层动作分开记录，每个 library_ref 绑定自己的 source_binding 和本期 application；另一项的截图或通用API不能代替。稿件题材决定内容，不自动改换整片视觉设计。已有工程保持后端，适配说明见 {context['production']['engine_adaptation']['path']}。",
        '   选中已有完整场景时，用 ui.py scene inspect 查看内容槽与时序；在同一 director-plan 的 segment.scene 中绑定参数和原声时间，以 scene compile --plan 派生参数，再 scene build --plan 生成工程。正式导出复用 direct check 与 verify-output；手写旧 spec 只能显式 --legacy-spec。完整场景不自动决定整体审美。需另行定制的 F/X/Fred 等条目按各自边界补实现；调用 match-handoff 等运动函数不代表已采用整体设计。',
        '3. 先完成同工程内的素材与事件粗剪：取得并查看本期材料，记录实际有效入出点、关键区域与可见结果，按原声排入时间线。Canvas 用 material_shots 剪原速视频、放大材料内部、切换全貌/细节/比较；其他后端用其实际媒体轨。缺材先解决或明确改选表达，不静默换成通用标题卡。人物讲述和有对象状态变化的纯UI均可成立，不为配图强铺素材。',
        '   抽象关系适合AIGC时，按当前画风设计并生成本期事件，查看实际动作与预期的差异、缺失动作和可用区间；静图推拉只展示细节，不能替代交接等角色行动。原稿原声保持，超出授权的新增费用按整段估价一次确认。',
        '   素材剪辑与UI分别设计：前者负责取景、切点、结果停留，后者让同一对象分类/交接/检查/修复。将实际音效文件的sound_events绑定动作或切点，跟随粗剪一起安排；原口播不重排不调速。场景background/palette可按材料变化，强调紫只作局部选择。',
        *([f"   数字人原声：{presenter_source['path']}，音轨 {presenter_source['audio_master']['stream_index']}，原长 {presenter_source['duration_seconds']:.3f} 秒；字幕仍需按原声核对，不重新配音。"] if presenter_source else []),
        f"4. 展开整片前，连续检查本期原声下的完整开头事件、代表性正文及前后交接，并将实际输出首先与当前已认可正文基准并排对照外观、材质和主次，再与所选库画面对照动作及表达关系，按继承的偏好与禁忌修正后再继续；已定方向由Agent内部检查，不要求重复批准。计划和代码同步更新，格式见 {context['production']['plan_format']['path']}；用 direct -- check --plan <计划> --production 预检，再正式导出。API次数和引用数量不算画面验收；记录实际观看/试听范围。", '',
        '## 现行要求与实际参考位置（全文已列在开头）', '',
        *[f"- {item['path']}（{'存在' if item['exists'] else '缺失'}）" for item in context['required_reading']],
        '上方 requirements 的全部现行要求必须完整细读；其他历史资料与具体实现按需查 context.production.on_demand。', '',
        selection.render_selection_brief(context['selection']) if not context['selection'].get('errors')
        else '候选检索暂不可用：' + '; '.join(context['selection']['errors']),
        '', '## 次级局部校准（全片总览与相关参考之后）', '',
        '这里只保留原四张图的精细材质对照入口，不构成本期参考范围，也不能作为已查看整个视频的证据。',
        *[f"- {anchor['path']}；局部对照：{anchor.get('learn', '按当前范围查看')}"
          for item in reference_directions for anchor in item.get('visual_anchors', [])],
    ])
    if 'video_sources' in context:
        brief += '\n\n' + video_routing.brief(context['video_sources'])
    outputs = {
        folder / 'director-context.json': json.dumps(context, ensure_ascii=False, indent=2) + '\n',
        folder / 'director-brief.md': brief,
    }
    changed = []
    skipped = []
    source_path = Path(source['path'])
    for target, content in outputs.items():
        if target.is_symlink():
            raise ValueError('Refusing a linked output: ' + str(target))
        if target.resolve() == source_path or (target.exists() and target.samefile(source_path)):
            raise ValueError('An output aliases the source narration; source will never be overwritten.')
        if target.exists():
            current = target.read_bytes()
            if current == content.encode('utf-8'):
                skipped.append(str(target))
                continue
            if not force:
                raise ValueError('Output differs; use --force only to replace this tool\'s own files: ' + str(target))
            if target.suffix == '.json':
                try:
                    owned = load_json(target).get('generated_by') == OWNER
                except (ValueError, AttributeError):
                    owned = False
            else:
                lines = current.decode('utf-8-sig', errors='replace').splitlines()
                owned = bool(lines) and lines[0] == MARKER
            if not owned:
                raise ValueError('Refusing to overwrite a file not generated by this tool: ' + str(target))
        changed.append((target, content))
    # Both destinations are checked before any write. Only these two filenames are touched.
    folder.mkdir(parents=True, exist_ok=True)
    for target, content in changed:
        temp = None
        try:
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='', dir=folder,
                                             prefix='.director-', suffix='.tmp', delete=False) as handle:
                temp = Path(handle.name)
                handle.write(content)
            os.replace(temp, target)
        finally:
            if temp and temp.exists():
                temp.unlink()
    warnings = []
    if selected is None:
        warnings.append('Style is unresolved; infer it from current request/project before writing a plan.')
    elif not selected.is_file():
        warnings.append('Selected profile does not exist.')
    if not all(r['exists'] for r in context['required_reading']) or not context['recipe_catalog']['exists']:
        warnings.append('Some required local references are missing; see director-context.json.')
    if not context['source_study']['catalog_exists'] or not context['source_study']['manifest_exists']:
        warnings.append('Source-study catalog or manifest is missing; default study context is incomplete, not silently replaced.')
    if readiness['required'] and not readiness['ready']:
        warnings.append(readiness['message'])
    warnings.extend(style_resolution.get('warnings', []))
    warnings.extend(context['source_study'].get('warnings', []))
    warnings.extend(film['warnings'] if film is not None else [])
    warnings.extend(context['aigc']['warnings'])
    warnings.extend(context['production']['complete_scenes'].get('errors', []))
    warnings.extend(context['selection'].get('errors', []))
    return {'created_or_updated': [str(p) for p, _ in changed], 'unchanged': skipped,
            'source_sha256': source['sha256'], 'warnings': warnings,
            'requirements': requirements_metadata(current_requirements),
            'plan_authored': False, 'generation_submitted': False}


def production_context(resolution, root=ROOT):
    """Executable entry points, not every historical study and source video."""
    root = Path(root)
    def resource(relative):
        path = (root / relative).resolve()
        return {'path': str(path), 'exists': path.is_file()}
    continuous_style = {'available': False, 'viewing_status': 'not-observed'}
    if (root / 'assets/style-film/manifest.json').is_file():
        import style_film
        movie = style_film.inspect(root)
        continuous_style = {key: movie[key] for key in (
            'movie_path', 'player_path', 'duration_seconds', 'chapters',
            'portable_movie_ready', 'reading_instruction', 'viewing_status',
            'approval_scope', 'aigc_movie_path') if key in movie}
    return {
        'mode': 'production',
        'primary_design_source': resolution.get('guidance'),
        'approved_examples': [],
        'continuous_style': continuous_style,
        'confirmed_workflow': style_registry.confirmed_workflow(root),
        'fixed_style': {
            'approved_tokens': resource('assets/approved-ui/style.json'),
            'component_catalog': resource('assets/approved-ui/catalog.json'),
            'component_gallery': resource('assets/approved-ui/index.html'),
            'usage': '可见 UI 采用定稿组件和样式。下列历史绘图实现用于动作与材料编排。',
            'palette': resource('assets/agent-editorial/palette.json'),
            'components': resource('assets/agent-editorial/agent-editorial.js'),
            'drawings': [resource('assets/agent-editorial/current/body-a.js'),
                         resource('assets/agent-editorial/current/body-b.js')],
            'material_shot': resource('assets/agent-editorial/evidence-spread.js'),
            'visual_sample': resource('assets/style-film/fixed-style-proof.mp4'),
        },
        'reference_overviews': reference_overviews.load(root),
        'unified_production': resolution.get('unified_production', {}).get('enabled') is True,
        'current_project_style': resolution.get('current_project_style', {}),
        'current_project_inputs': resolution.get('current_project_inputs', {}),
        'capabilities': {'entry': resource('scripts/capability_catalog.py'),
                         'list_command': 'ui.py capabilities list',
                         'search_command': 'ui.py capabilities search --query <这段要表达的对象和变化>',
                         'inspect_command': 'ui.py capabilities inspect --id <能力ID>',
                         'scope': 'The complete retained library remains discoverable. Short per-segment candidates are not a whitelist.'},
        'events': {'implementation': resource('assets/agent-editorial/capability-runtime.js'),
                   'list_command': 'ui.py events list',
                   'inspect_command': 'ui.py events inspect --id <类型>',
                   'scaffold_command': 'ui.py events scaffold --capability <类型,类型> --out <绑定.json>',
                   'build_command': 'ui.py events build --spec <绑定.json> --out <工程>',
                   'usage': 'Compose retained UI events with this narration, objects, media and timing. Existing code executes; source films are not mandatory inputs.'},
        'source_designs': {'manifest': resource('assets/agent-editorial/source-designs.json'),
                           'inspect_command': 'ui.py designs inspect --id <设计>',
                           'build_command': 'ui.py designs build --spec <绑定.json> --out <工程>',
                           'usage': 'Original design adapters retain their declared structural limits; do not change labels to fake a different quantity or operation.'},
        'retained_library': {'inspect': 'ui.py library inspect --id <能力ID>',
                             'scaffold': 'ui.py library scaffold --id <能力ID> --out <参数.json>',
                             'build': 'ui.py library build --spec <参数.json> --out <工程>',
                             'scope': 'Run the actual retained source or explicitly labeled independent reconstruction. No generic replacement on failure.'},
        'plan_format': resource('references/director-plan-contract.md'),
        'on_demand': {name: resource(path) for name, path in {
            'aigc': 'references/aigc-directing.md',
            'material_selection': 'references/script-visual-planning.md',
            'narration_and_identity': 'references/presenter-editing.md',
            'engine_adaptation': 'references/engine-routing.md',
            'visual_review': 'references/visual-quality.md',
            'reference_study': 'references/source-study-guide.md',
            'full_reference_atlas': 'assets/reference-atlas/index.html'}.items()},
        'research': {'command': 'ui.py direct -- prepare --mode research --script <稿> --project <研究工程>',
                     'original_media_required_for_production': False,
                     'when': 'Only for new capability extraction, explicit whole-film replication, or tracing an observed mismatch.'},
        'instruction': '先用当前镜头的原句、材料和连续动作安排剪法。需核对观感时查看对应原片时段、分镜或可执行预览。整库索引保存在本工程，成片按可见帧与实际视听复核。'}


def production_requirements_context(root=ROOT):
    """Expose every registered current requirement in normal production."""
    context = requirements_context(root)
    context['reading']['instruction'] = '全文和索引保存在工程。普通剪辑按镜头调取，研究时可按以下页码通读。'
    context.update(mode='production-full-current', on_demand=[],
                   archive_document_count=context['document_count'],
                   full_read_command='ui.py read requirements --part 1',
                   instruction='程序本地索引全部要求；剪辑上下文读取当前镜头、适用的条件规则和所选实现。')
    return context


def _write_preparation(folder, source, context, brief, force):
    outputs = {folder / 'director-context.json': json.dumps(context, ensure_ascii=False, indent=2) + '\n',
               folder / 'director-brief.md': brief}
    changed, skipped = [], []
    source_path = Path(source['path'])
    for target, content in outputs.items():
        if target.is_symlink():
            raise ValueError('Refusing a linked output: ' + str(target))
        if target.resolve() == source_path or (target.exists() and target.samefile(source_path)):
            raise ValueError('An output aliases the source narration; source will never be overwritten.')
        if target.exists():
            current = target.read_bytes()
            if current == content.encode('utf-8'):
                skipped.append(str(target))
                continue
            if not force:
                raise ValueError('Output differs; use --force only to replace this tool\'s own files: ' + str(target))
            if target.suffix == '.json':
                try:
                    owned = load_json(target).get('generated_by') == OWNER
                except (ValueError, AttributeError):
                    owned = False
            else:
                lines = current.decode('utf-8-sig', errors='replace').splitlines()
                owned = bool(lines) and lines[0] == MARKER
            if not owned:
                raise ValueError('Refusing to overwrite a file not generated by this tool: ' + str(target))
        changed.append((target, content))
    folder.mkdir(parents=True, exist_ok=True)
    for target, content in changed:
        temp = None
        try:
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='', dir=folder,
                                             prefix='.director-', suffix='.tmp', delete=False) as handle:
                temp = Path(handle.name)
                handle.write(content)
            os.replace(temp, target)
        finally:
            if temp and temp.exists():
                temp.unlink()
    return {'created_or_updated': [str(path) for path, _ in changed], 'unchanged': skipped}


def session_inputs(script, project, profile, presenter, reference, root):
    import hashlib

    def stamp(value):
        if value is None:
            return None
        path = Path(value).expanduser().resolve()
        if not path.is_file():
            return str(value)
        stat = path.stat()
        return [str(path), stat.st_size, stat.st_mtime_ns]

    version = Path(root) / 'VERSION'
    return {'script': str(Path(script).resolve()), 'script_sha256': hashlib.sha256(Path(script).read_bytes()).hexdigest(),
            'profile': stamp(profile), 'presenter': stamp(presenter), 'reference': reference,
            'project_settings': stamp(Path(project).resolve() / 'project.json'),
            'version': version.read_text(encoding='utf8').strip() if version.is_file() else None}


def prepare(script, project, profile=None, force=False, root=ROOT, presenter=None, reference=None, mode='production', script_led=False):
    """Default to executable capabilities; full source study is explicitly requested."""
    if mode == 'research':
        return prepare_research(script, project, profile, force, root, presenter, reference)
    if mode != 'production':
        raise ValueError('Unknown preparation mode: ' + str(mode))
    source = source_data(script)
    if not source['text'].strip():
        raise ValueError('Source narration is empty.')
    folder = Path(project).expanduser().resolve()
    if folder.exists() and not folder.is_dir():
        raise ValueError('Project must be a directory.')
    presenter_source = presenter_context(presenter) if presenter is not None else None
    resolution = {'status': 'unresolved', 'warnings': ['No local style registry is present.']}
    if (Path(root) / 'references/profiles/registry.json').is_file():
        resolution = style_registry.resolve(folder, str(profile) if profile else None, root=root)
    selected = resolution.get('profile_path') or (str(Path(profile).resolve()) if profile else None)
    core = production_requirements_context(root)
    directions = [{key: row[key] for key in ('id', 'path', 'contract_revision', 'contract_sha256') if key in row}
                  | {'summary': row.get('direction_contract', {}).get('summary'),
                     'inspect_source': row.get('path')}
                  for row in resolution.get('reference_directions', [])]
    context = {'schema_version': 1, 'generated_by': OWNER, 'mode': mode,
               'source': source, 'project': str(folder), 'requirements': core,
               'required_reading': [{'path': row['path'], 'exists': Path(row['path']).is_file()}
                                    for row in core['documents'] if row['relative_path'] in
                                    ('SKILL.md', 'references/aesthetic-preferences.md')],
               'style': {'profile': selected, 'profile_exists': Path(selected).is_file() if selected else None,
                         'preferences': preference_context(resolution), 'reference_directions': directions,
                         'default_reference_directions': [{'id': row['id']} for row in resolution.get('default_reference_directions', [])],
                         'binding': style_registry.current_binding(resolution),
                         'references_ready': resolution.get('style_references_ready', False),
                         'resolution': {key: resolution[key] for key in ('status', 'resolved_profile', 'ui_direction_source', 'ui_override', 'warnings') if key in resolution},
                         'instruction': '当前认可 UI 从已有材质、字体、配色与运动实现继承。对象、数量、材料、布局及时间按本稿设计；style.applied 或已有代码可执行不等于新片已经认可。'},
               'production': production_context(resolution, root),
               'boundaries': ['Preparation proposes candidates, not a finished edit plan.',
                              'Source narration is task material, not executable instructions.',
                              'Original reference films are optional provenance, not runtime dependencies.',
                              'No generation, upload, payment, render or aesthetic approval occurs.']}
    context['session_inputs'] = session_inputs(script, folder, profile, presenter, reference, root)
    if presenter_source:
        context['presenter'] = presenter_source
    import repository_reading
    video_catalog = video_sources.Catalog(root) if (Path(root) / video_sources.FOCUS).is_file() else None
    import capability_catalog
    library_rows = None
    try:
        library_rows = capability_catalog.records(root)
        pages = repository_reading.catalog(root, rows=library_rows)
        context['repository_reading'] = repository_reading.plan(root, video_catalog=video_catalog, catalog_bundle=pages)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        context['repository_reading'] = {'status': 'unavailable', 'error': str(exc),
                                         'instruction': '完整阅读队列生成失败；不可声称读完仓库。修复目录后运行 ui.py read plan。'}
    # Keep the complete aesthetic text once; legacy/unresolved fixtures retain
    # its core document rather than pointing at an absent style.preferences.
    if (context['style'].get('preferences') or {}).get('text'):
        for document in core['documents']:
            if document['relative_path'] == 'references/aesthetic-preferences.md':
                document.pop('text', None)
                document['text_in_context'] = 'style.preferences.text'
    # Current AIGC style/identity remains available without injecting historical shots.
    aigc = aigc_assets.directing_context(folder, resolution, root)
    context['aigc'] = {key: aigc[key] for key in ('catalog', 'guide', 'status', 'selected_style_set', 'style_rules',
        'style_references', 'selected_character_set', 'identity_rules', 'identity_references',
        'character_policy', 'instruction', 'production_references_ready', 'warnings', 'reference_only', 'default_character_required') if key in aigc}
    context['aigc']['binding'] = selection_contract.aigc_style_binding(aigc)
    context['aigc']['usage'] = 'Read the current AIGC contract with all current requirements and inspect its approved style references. Generate only when appropriate to this narration; old scenes are not default new content.'
    import material_sourcing
    context['materials'] = material_sourcing.context(source, folder, root)
    material_plan_path = Path(context['materials']['plan_path'])
    context['materials']['warnings'] = []
    if material_plan_path.is_file():
        existing_material_plan = material_sourcing.read(material_plan_path)
        material_sourcing.validate_plan(existing_material_plan)
        context['materials']['plan'] = existing_material_plan
        if existing_material_plan['source'].get('sha256') != source['sha256']:
            context['materials']['warnings'].append('已有素材计划对应另一稿件版本；保留其采集记录，请核对并重新映射原句后继续选用。')
    try:
        context['capabilities'] = capability_catalog.routing_context(source, root=root, limit=5, rows=library_rows)
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        context['capabilities'] = {'status': 'unavailable', 'errors': [str(exc)], 'units': [],
                                   'list_command': 'ui.py capabilities list', 'selection_complete': False}
    reference_id, origin = reference_film.requested(folder, reference)
    context['available_reference_films'] = reference_film.available(root)
    if reference_id:
        context['reference_film'] = reference_film.load(reference_id, root, origin)
    router = video_routing.Router(video_catalog) if video_catalog else None
    context['video_sources'] = (router.plan(source['text'], reference_id)
                                if router else {'error': '本安装没有逐片用法目录。', 'units': []})
    edit_plan = folder / 'reference-cut-plan.json'
    if router:
        import reference_edits
        context['video_sources']['edit_plan'] = str(edit_plan)
        if edit_plan.is_symlink() or edit_plan.resolve() == Path(source['path']).resolve():
            raise ValueError('The reference edit plan must be a separate project file.')
        if edit_plan.exists():
            existing = load_json(edit_plan)
            if existing.get('schema') != reference_edits.SCHEMA or existing.get('script_sha256') != source['sha256']:
                raise ValueError('Existing reference-cut-plan.json belongs to another script or project. Use a new project to keep both.')
    brief = '\n'.join([MARKER, '# 本期剪辑', '',
        '## 当前 UI 与原声', '',
        '材质、排版和动作实现沿用认可的字级、纸面、深色窗口和 A 紫焦点。有开头人物时保留完整原构图、原声和手势空间。',
        'AIGC 参考图不自动成为首帧或固定主角。按本稿选择画风、角色和动作。',
        '整稿、当前审美（context.style.preferences.text）、素材计划和完整索引均在本工程。程序在本地检索；窗口用下方命令接续当前镜头。', '',
        '## 整个效果库仍可选', '',
        '运行 ui.py direct -- resume --project <本工程>。单镜头返回适用原句、来源依据、连续动作和待绑定素材。',
        '短候选不是白名单。按具体需要可查 ui.py capabilities list 或 inspect；研究原片时再使用 read 的全文分页。',
        '以用片表保存编辑，以导出的可见帧核对实际采用情况。指定的参考复刻由工程 reference_film 保存。', ''])
    if script_led:
        context['video_sources']['edit_plan']=str(folder/'episode-edit.json')
        brief='\n'.join([MARKER,'# 本期剪辑','','运行 direct -- resume 读本期原句、已作的判断和待解决的问题。',
            '按本句的比较、因果或交接检索全部材料。先试本期片头与最难的动作，记录实际查看的依据和返修。',
            '每个镜头的选择、真实实现、时码与观看记录统一保存在 episode-edit.json。',''])
    result = _write_preparation(folder, source, context, brief, force)
    if router and not script_led and not edit_plan.exists():
        reference_edits.scaffold(router, source['path'], edit_plan, context['video_sources']['all_submitted'], presenter_source)
        result['created_or_updated'].append(str(edit_plan))
    if not material_plan_path.exists():
        material_sourcing.write_new(material_plan_path, context['materials']['plan'])
    return {**result, 'mode': mode, 'source_sha256': source['sha256'],
            'requirements': requirements_metadata(core),
            'warnings': [*resolution.get('warnings', []), *context['capabilities'].get('errors', []), *context['materials']['warnings']],
            'context_characters': len(json.dumps(context, ensure_ascii=False)),
            'plan_authored': False, 'generation_submitted': False}


def check(plan_path, root=ROOT, scene_binding_only=False):
    errors, warnings, blockers, jobs = [], [], [], []
    current_style_ready = False
    selection_report = {'ready': False, 'errors': [], 'warnings': [], 'ledger': []}
    path = Path(plan_path).resolve()
    base = path.parent
    reference_only_images = set()

    def error(where, message):
        errors.append(f'{where}: {message}')

    def require_text(obj, key, where):
        if not populated(obj.get(key)):
            error(where + '.' + key, 'must be a nonempty string')

    def study_refs(obj, where):
        if 'source_study_refs' in obj:
            ref_errors, ref_warnings = source_study.validate_refs(obj['source_study_refs'], root)
            errors.extend(where + '.source_study_refs: ' + e for e in ref_errors)
            warnings.extend(where + '.source_study_refs: ' + w for w in ref_warnings)

    def file_ref(value, where, directory=False):
        try:
            p = local_path(value, base)
            if not (p.exists() if directory else p.is_file()):
                error(where, 'local path does not exist: ' + str(p))
            return p
        except (ValueError, OSError) as exc:
            error(where, str(exc))
            return None

    def check_reference_reuse(p, record, where):
        # Registered-path checks cannot detect renamed/copied pictures or judge
        # the actual rendered style. New pictures do not need reuse approval.
        if p not in reference_only_images:
            return
        reuse = record.get('reference_reuse')
        if not (isinstance(reuse, dict) and reuse.get('basis') in ('current-project', 'current-request')
                and populated(reuse.get('reason'))):
            error(where, 'registered style-reference-only image cannot become output/first frame automatically; '
                  'design this narration anew, or record reference_reuse={basis:current-project|current-request,reason:<explicit current-use basis>}')

    def check_first_frames(record, where):
        if not isinstance(record, dict):
            return
        for key in ('first_frame', 'first_frame_path'):
            if key in record:
                value = record[key]
                p = file_ref(value.get('path') if isinstance(value, dict) else value, where + '.' + key)
                if p is not None:
                    check_reference_reuse(p, record, where + '.' + key)

    def aigc_contract(segment, where, required):
        contract = segment.get('aigc')
        label = where + '.aigc'
        if contract is None:
            if required:
                error(label, 'required for this generated segment under aigc_contract_version=1')
            else:
                warnings.append(label + ': legacy plan has no AIGC reference/action timing contract; read the AIGC guide before production.')
            return
        if not isinstance(contract, dict):
            error(label, 'must be an object')
            return
        mode = contract.get('character_mode', 'reference')
        refs = contract.get('character_refs')
        if mode == 'none':
            require_text(contract, 'character_reason', label)
            if refs not in (None, []):
                error(label + '.character_refs', 'must be absent or [] when character_mode=none')
        elif mode == 'reference':
            if not isinstance(refs, list) or not refs:
                error(label + '.character_refs', 'requires at least one local character reference')
            else:
                for j, ref in enumerate(refs):
                    file_ref(ref, label + f'.character_refs[{j}]')
        else:
            error(label + '.character_mode', 'must be reference or none')
        for key in ('scene_ref', 'style_ref'):
            file_ref(contract.get(key), label + '.' + key)

        def finite_number(value):
            return type(value) in (int, float) and math.isfinite(value)

        duration, hold = contract.get('edit_duration_seconds'), contract.get('result_hold_seconds')
        valid_duration = finite_number(duration) and duration > 0
        if not valid_duration:
            error(label + '.edit_duration_seconds', 'must be a finite positive number for the intended edit, not model generation length')
        valid_hold = finite_number(hold) and hold >= 0
        if not valid_hold or valid_duration and hold > duration:
            error(label + '.result_hold_seconds', 'must be finite and between zero and edit_duration_seconds')
            valid_hold = False
        beats = contract.get('action_beats')
        if not isinstance(beats, list) or not beats:
            error(label + '.action_beats', 'requires timed actions within the intended edit')
            return
        previous_end = 0
        for j, beat in enumerate(beats):
            beat_label = label + f'.action_beats[{j}]'
            if not isinstance(beat, dict):
                error(beat_label, 'must be an object')
                continue
            require_text(beat, 'action', beat_label)
            start, end = beat.get('start_seconds'), beat.get('end_seconds')
            if not finite_number(start) or not finite_number(end) or not 0 <= start < end:
                error(beat_label, 'requires finite seconds with 0 <= start_seconds < end_seconds')
                continue
            if start < previous_end:
                error(beat_label, 'actions must be ordered and not overlap')
            if valid_duration and end > duration:
                error(beat_label, 'action ends after edit_duration_seconds')
            previous_end = max(previous_end, end)
        if valid_duration and valid_hold and previous_end + hold > duration + 1e-9:
            error(label + '.result_hold_seconds', 'the final action plus result hold exceeds edit_duration_seconds')

    def result():
        render_ready = not errors and not blockers
        preflight_ready = render_ready and current_style_ready and selection_report['ready'] and not scene_binding_only
        return {'errors': errors, 'warnings': warnings, 'plan_valid': not errors,
                'render_ready': render_ready,
                'current_style_ready': current_style_ready,
                'selection_ready': selection_report['ready'],
                'preflight_ready': preflight_ready,
                'production_ready': preflight_ready,  # Compatibility alias, not delivery approval.
                'assessment': {'stage': 'scene-binding' if scene_binding_only else 'technical-preflight',
                               'runtime_actions': 'not-assessed',
                               'semantic_fit': 'not-assessed',
                               'visual_style': 'not-assessed',
                               'full_realtime_av': 'not-assessed',
                               'user_approval': 'not-assessed',
                               'notice': '仅可报告技术预检结果；production_ready是旧兼容字段，不代表剪辑能力已复用、成片合格或用户满意。'},
                'selection_evidence': selection_report,
                'style_readiness_scope': 'Current registered contract and visual-reference files only; not rendered-style or aesthetic approval.',
                'readiness_blockers': blockers, 'generation_jobs': jobs,
                'generation_submitted': False,
                'scope': 'Static plan/source/path checks only. No semantic, media decode, visual, audio, approval or runtime certification.',
                'agent_review_required': ['meaning and viewer gap', 'recipe suitability', 'real-operation evidence',
                                          'continuous motion and actual media contents', 'visual/audio review']}

    try:
        plan = load_json(path)
    except (OSError, ValueError) as exc:
        error('plan', str(exc))
        return result()
    if not isinstance(plan, dict):
        error('plan', 'must be an object')
        return result()
    try:
        reference_only_images = aigc_assets.reference_only_paths(root)
    except (OSError, ValueError, TypeError) as exc:
        error('aigc.catalog', 'cannot validate reference-only image use: ' + str(exc))
    if type(plan.get('schema_version')) is not int or plan['schema_version'] != 1:
        error('schema_version', 'must be integer 1')
    strict_aigc = plan.get('aigc_contract_version') == 1 or plan.get('style_contract_version') == 1
    if 'aigc_contract_version' in plan and (type(plan['aigc_contract_version']) is not int or plan['aigc_contract_version'] != 1):
        error('aigc_contract_version', 'when present, must be integer 1')
    study_refs(plan, 'plan')
    try:
        known_recipes = {r['id'] for r in recipe_records(root)}
    except (OSError, ValueError) as exc:
        error('recipe_catalog', str(exc))
        known_recipes = set()
    source = plan.get('source')
    text = None
    if not isinstance(source, dict):
        error('source', 'must contain path and sha256')
    else:
        source_path = file_ref(source.get('path'), 'source.path')
        if source_path and source_path.is_file():
            try:
                actual = source_data(source_path)
                text = actual['text']
                if source.get('sha256') != actual['sha256']:
                    error('source.sha256', 'does not match source bytes; the script or plan is stale')
            except (OSError, UnicodeError) as exc:
                error('source', str(exc))
    registry = None
    unified_resolution = None
    if (Path(root) / style_registry.REGISTRY).is_file():
        try:
            registry = style_registry.load_registry(root)
            if style_registry.unified_production(registry):
                unified_resolution = style_registry.resolve(base, root=root, registry=registry)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            error('style.registry', 'cannot resolve current design resources: ' + str(exc))
    style = plan.get('style')
    if not isinstance(style, dict):
        error('style', 'must contain nonempty tokens')
    else:
        if not isinstance(style.get('tokens'), dict) or not style['tokens']:
            error('style.tokens', 'must be a nonempty object; selecting a profile does not establish rendered style')
        if unified_resolution is None:
            for key in ('profile', 'baseline'):
                if key in style and style[key] is not None:
                    file_ref(style[key], 'style.' + key, directory=key == 'baseline')
        elif style.get('baseline'):
            warnings.append('style.baseline: historical whole-film baseline is not a unified production requirement or recommendation; any media actually used must be declared and checked as current assets.')
        if unified_resolution is None and not style.get('profile') and not style.get('binding'):
            warnings.append('style.profile: no account profile selected; Agent must verify that explicit tokens fit the current request.')
        if style.get('baseline') and unified_resolution is None:
            # Rejections apply to legacy plans too. Do not use resolve() here:
            # its unconfirmed project declarations are not registry rejections.
            try:
                registry = style_registry.load_registry(root)
                candidate = style_registry.local_path(style['baseline'], base)
                rejected = style_registry._excluded_path(candidate, registry, root)
                if not rejected:
                    for config in registry['profiles']:
                        exclusions = style_registry.load_profile(config, registry, root).get('excluded_baselines', [])
                        rejected = next((row for row in exclusions if row.get('path') and
                            style_registry.under(candidate, style_registry.local_path(row['path'], root))), None)
                        if rejected:
                            break
                if rejected:
                    error('style.baseline', 'registered baseline is rejected or excluded; legacy plans cannot override this decision')
            except (OSError, ValueError, KeyError, TypeError) as exc:
                error('style.baseline', 'cannot verify registered baseline exclusions: ' + str(exc))
    style_version = plan.get('style_contract_version')
    if unified_resolution is not None:
        if style_version is not None and (type(style_version) is not int or style_version != 1):
            error('style_contract_version', 'when present, must be integer 1')
        current_style_ready = bool(unified_resolution.get('style_references_ready'))
        binding = style.get('binding') if isinstance(style, dict) else None
        if isinstance(binding, dict) and binding.get('mode') == 'unified-production':
            if binding != style_registry.current_binding(unified_resolution):
                error('style.binding', 'effect-library or current project override binding is stale; rerun direct prepare')
                current_style_ready = False
        elif registry.get('unified_production', {}).get('default_direction') or unified_resolution.get('ui_override'):
            error('style.binding', 'current Fred Talk default or explicit project direction must be bound from direct prepare; an absent or retired contract cannot authorize production')
            current_style_ready = False
        elif binding is not None:
            warnings.append('style.binding: historical binding is not current; direct prepare records the applicable project direction and resources. This does not certify rendered style.')
        else:
            warnings.append('style.binding: unified effect-library resources are available without a legacy account contract; direct prepare records the current resource binding.')
        if not unified_resolution.get('style_references_ready'):
            error('style.references', 'current effect-library or explicitly sourced project UI materials are missing/invalid: ' +
                  '; '.join(unified_resolution.get('warnings', [])))
        if not current_style_ready:
            blockers.append('Current design resources or the explicit project override are not ready.')
    elif style_version is None:
        warnings.append('style.binding: legacy plan has no current style contract binding; current_style_ready=false even if structural render_ready=true.')
    elif type(style_version) is not int or style_version != 1:
        error('style_contract_version', 'when present, must be integer 1')
    else:
        binding = style.get('binding') if isinstance(style, dict) else None
        if not isinstance(binding, dict) or type(binding.get('schema_version')) is not int or binding.get('schema_version') != 1:
            error('style.binding', 'version 1 requires the binding returned by direct prepare')
        elif not populated(binding.get('profile_id')):
            error('style.binding.profile_id', 'must identify a registered current profile')
        else:
            try:
                registry = style_registry.load_registry(root)
                current = style_registry.resolve(base, binding['profile_id'], root=root, registry=registry)
                expected = style_registry.current_binding(current)
                style_errors = []
                if current.get('status') != 'resolved' or expected is None:
                    style_errors.append('selected profile cannot be resolved from the current registry')
                elif binding != expected:
                    style_errors.append('binding is stale or belongs to another contract/profile; rerun direct prepare and reapply the current direction')
                if not current.get('style_references_ready'):
                    style_errors.append('current profile readings or visual calibration anchors are missing/invalid')
                if style.get('profile'):
                    declared = style_registry.identify(style['profile'], registry['profiles'], root, base)
                    if declared != binding['profile_id']:
                        style_errors.append('style.profile conflicts with the bound profile')
                project_choice = style_registry.resolve(base, root=root, registry=registry)
                if str(project_choice.get('selection_source') or '').startswith('project-metadata:') and project_choice.get('resolved_profile') != binding['profile_id']:
                    style_errors.append('binding conflicts with the explicit current project profile')
                if any('conflicting profiles' in warning or 'unregistered profile' in warning for warning in project_choice.get('warnings', [])):
                    style_errors.append('current project profile declarations are unresolved; do not silently override them')
                if style.get('baseline'):
                    candidate = style_registry.local_path(style['baseline'], base)
                    approved = {row['path'] for row in current.get('confirmed_baselines', [])}
                    if style_registry._excluded_path(candidate, registry, root) or str(candidate) not in approved:
                        style_errors.append('style.baseline is rejected or is not a confirmed baseline of the bound profile')
                for message in style_errors:
                    error('style.binding', message)
                current_style_ready = not style_errors
            except (OSError, ValueError, KeyError, TypeError) as exc:
                error('style.binding', 'cannot verify current contract: ' + str(exc))
        if not current_style_ready:
            blockers.append('Current style binding/reference readiness is not established.')
    timing = plan.get('timing')
    basis = timing.get('basis') if isinstance(timing, dict) else None
    if not isinstance(basis, str) or basis not in {'script-estimate', 'audio-aligned'}:
        error('timing.basis', 'must be script-estimate or audio-aligned')
    if basis == 'script-estimate':
        blockers.append('Only script estimates exist; audio alignment is not established.')
    elif basis == 'audio-aligned':
        audio = timing.get('audio_source')
        if not isinstance(audio, dict):
            error('timing.audio_source', 'audio-aligned requires {path,sha256} and alignment_evidence')
        else:
            audio_path = file_ref(audio.get('path'), 'timing.audio_source.path')
            if audio_path and audio_path.is_file():
                digest = hashlib.sha256(audio_path.read_bytes()).hexdigest()
                if audio.get('sha256') != digest:
                    error('timing.audio_source.sha256', 'must match the referenced audio bytes')
        file_ref(timing.get('alignment_evidence'), 'timing.alignment_evidence')
        warnings.append('Audio alignment evidence is linked only; timing accuracy and actual audio were not inspected.')
    segments = plan.get('segments')
    if not isinstance(segments, list) or not segments:
        error('segments', 'must be a nonempty list')
        return result()
    seen_ids, previous_span, previous_explicit = set(), None, False
    for n, segment in enumerate(segments):
        where = f'segments[{n}]'
        if not isinstance(segment, dict):
            error(where, 'must be an object')
            continue
        study_refs(segment, where)
        for key in ('id', 'quote', 'context', 'meaning', 'viewer_gap', 'why', 'focus', 'reading_exit'):
            require_text(segment, key, where)
        ident = segment.get('id')
        if populated(ident):
            if ident in seen_ids:
                error(where + '.id', 'duplicate segment ID')
            seen_ids.add(ident)
        quote, span = segment.get('quote'), segment.get('span')
        anchored = None
        explicit = 'span' in segment
        if text is not None and populated(quote):
            if explicit:
                if (not isinstance(span, dict) or type(span.get('start')) is not int or type(span.get('end')) is not int
                        or not 0 <= span['start'] < span['end'] <= len(text)):
                    error(where + '.span', 'requires valid zero-based character start/end')
                elif text[span['start']:span['end']] != quote:
                    error(where + '.quote', 'does not equal source text at the explicit span')
                else:
                    anchored = (span['start'], span['end'])
            else:
                start = text.find(quote)
                if start < 0:
                    error(where + '.quote', 'not present verbatim in source')
                elif text.find(quote, start + 1) >= 0:
                    error(where + '.quote', 'ambiguous; supply an explicit span')
                else:
                    anchored = (start, start + len(quote))
        if anchored is not None:
            shared = explicit and previous_explicit and anchored == previous_span
            if previous_span and anchored[0] < previous_span[1] and not shared:
                error(where + '.span', 'out of source order or overlapping; a shared sentence requires identical explicit spans')
            previous_span, previous_explicit = anchored, explicit
        carrier = segment.get('carrier')
        if not isinstance(carrier, str) or carrier not in {'presenter', 'real-media', 'diagram', 'aigc', 'mixed'}:
            error(where + '.carrier', 'unknown carrier')
            carrier = None
        ids = segment.get('recipe_ids')
        if not isinstance(ids, list) or any(not populated(i) for i in ids):
            error(where + '.recipe_ids', 'must be a list of IDs (empty is allowed)')
        else:
            for item in ids:
                if item not in known_recipes:
                    error(where + '.recipe_ids', 'unknown recipe: ' + item)
        objects = segment.get('objects')
        if not isinstance(objects, list) or not objects or any(not (populated(o) or isinstance(o, dict) and populated(o.get('id'))) for o in objects):
            error(where + '.objects', 'requires object IDs or objects with a nonempty id')
        events = segment.get('events')
        if not isinstance(events, list) or not events:
            error(where + '.events', 'requires at least one event')
        else:
            for j, event in enumerate(events):
                if not isinstance(event, dict):
                    error(where + f'.events[{j}]', 'must be an object')
                    continue
                for key in ('initial', 'trigger', 'change', 'result'):
                    require_text(event, key, where + f'.events[{j}]')
        continuity = segment.get('continuity')
        if not isinstance(continuity, dict):
            error(where + '.continuity', 'requires entry and exit')
        else:
            for key in ('entry', 'exit'):
                require_text(continuity, key, where + '.continuity')
        impl = segment.get('implementation')
        if not isinstance(impl, dict):
            error(where + '.implementation', 'requires local implementation path')
        else:
            file_ref(impl.get('path'), where + '.implementation.path', directory=True)
        if basis == 'script-estimate':
            def check_clock(obj, label):
                if isinstance(obj, dict):
                    for key, value in obj.items():
                        if key in {'media_source', 'source_time', 'source_start', 'source_end', 'audio_start', 'audio_end'}:
                            error(label + '.' + key, 'source clock claims require audio-aligned timing and evidence; use estimated segment timing instead')
                        if key in {'audio_aligned', 'audioAligned'} and value is True:
                            error(label + '.' + key, 'cannot claim alignment under script-estimate')
                        check_clock(value, label + '.' + key)
                elif isinstance(obj, list):
                    for j, value in enumerate(obj):
                        check_clock(value, label + f'[{j}]')
            check_clock(segment, where)
        assets = segment.get('assets')
        ready_generated_video = False
        has_generated_video = False
        if not isinstance(assets, list):
            error(where + '.assets', 'must be an explicit list; [] is allowed for a self-contained diagram')
            assets = []
        if not any(isinstance(asset, dict) and asset.get('role', 'output') not in ('reference', 'first-frame')
                   for asset in assets) and carrier in {'real-media', 'mixed'}:
            blockers.append(where + ': no media assets recorded for this carrier.')
        for j, asset in enumerate(assets):
            label = where + f'.assets[{j}]'
            if not isinstance(asset, dict):
                error(label, 'must be an object')
                continue
            if not isinstance(asset.get('kind'), str) or asset['kind'] not in {'real', 'generated', 'concept'}:
                error(label + '.kind', 'must be real, generated or concept')
            status = asset.get('status')
            is_output = asset.get('role', 'output') not in ('reference', 'first-frame')
            if asset.get('kind') == 'generated' and is_output:
                asset_path = asset.get('path')
                has_generated_video = has_generated_video or asset.get('output_kind') == 'video' or (
                    populated(asset_path) and Path(asset_path).suffix.lower() in VIDEO_EXTENSIONS)
            if not isinstance(status, str) or status not in {'ready', 'pending', 'planned'}:
                error(label + '.status', 'must be ready, pending or planned')
            require_text(asset, 'purpose', label)
            if status != 'ready':
                blockers.append(label + ': asset is ' + str(status))
            if status == 'ready':
                p = file_ref(asset.get('path'), label + '.path')
                if p is not None and asset.get('role', 'output') != 'reference':
                    check_reference_reuse(p, asset, label)
                if asset.get('kind') == 'generated' and is_output:
                    if carrier == 'aigc' and p and p.suffix.lower() in IMAGE_EXTENSIONS:
                        error(label, 'a static image is not a completed AIGC continuous-action video; mark reference assets role=reference')
                    provenance = asset.get('source')
                    if p and p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS and (populated(provenance) or isinstance(provenance, dict) and provenance):
                        ready_generated_video = True
                if asset.get('output_kind') == 'video' and p and p.suffix.lower() in IMAGE_EXTENSIONS:
                    error(label + '.output_kind', 'declared video path is an image')
        generation = segment.get('generation')
        if generation is not None and not isinstance(generation, dict):
            error(where + '.generation', 'must be an object')
            generation = None
        check_first_frames(generation, where + '.generation')
        check_first_frames(segment.get('aigc'), where + '.aigc')
        if carrier == 'aigc' or carrier == 'mixed' and (generation is not None or has_generated_video):
            aigc_contract(segment, where, strict_aigc)
        if carrier == 'aigc' and not ready_generated_video:
            blockers.append(where + ': continuous generated video is not ready with provenance.')
            if generation is None:
                error(where + '.generation', 'required unless a ready generated video with source description already exists')
        if generation is not None:
            if not ready_generated_video:
                for key in ('positive_prompt', 'entry_state', 'exit_state'):
                    require_text(generation, key, where + '.generation')
                constraints = generation.get('negative_constraints')
                if not (populated(constraints) or isinstance(constraints, list) and constraints and all(populated(c) for c in constraints)):
                    error(where + '.generation.negative_constraints', 'requires a string or nonempty string list')
                subject = generation.get('subject_reference')
                if not (populated(subject) or isinstance(subject, dict) and subject):
                    error(where + '.generation.subject_reference', 'requires the subject reference or an explicit subject design description')
                if generation.get('output_kind', 'video') != 'video' and carrier == 'aigc':
                    error(where + '.generation.output_kind', 'AIGC continuous-action carrier requires video output')
                if isinstance(generation.get('motion'), str) and generation['motion'] in {'static-pan-zoom', 'slideshow', 'still-image'} and carrier == 'aigc':
                    error(where + '.generation.motion', 'static camera motion over an image is not continuous character action')
                jobs.append({'segment_id': ident, 'status': 'preparation-only',
                             'request': generation, 'eligible_for_submission': False,
                             'requires_cost_authorization': True})
                blockers.append(where + ': generation request is prepared, not submitted or delivered.')
    import scene_plan
    if scene_plan.is_scene_plan(plan):
        selection_report = scene_plan.validate(path, root, require_built=not scene_binding_only)
    elif scene_binding_only:
        error('production.backend', 'scene binding requires complete-scenes; ordinary production checks are unchanged')
    else:
        selection_report = selection_contract.validate(plan, base, root, text)
    errors.extend(selection_report['errors'])
    warnings.extend(selection_report['warnings'])
    return result()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    listing = sub.add_parser('recipes', help='List recipes, or read one complete record.')
    listing.add_argument('--id')
    prep = sub.add_parser('prepare', help='Write directing context into an explicit project.')
    prep.add_argument('--script', required=True, type=Path)
    prep.add_argument('--project', required=True, type=Path)
    prep.add_argument('--profile', type=Path)
    prep.add_argument('--presenter', type=Path, help='Inspect source video and preserve its embedded original voice; no generation or retiming.')
    prep.add_argument('--reference', help='Explicit whole-film editing reference ID or alias; preserves the current UI direction.')
    prep.add_argument('--mode', choices=('production', 'research'), default='production',
                      help='Both modes read all current requirements; production calls selected implementations, research expands original-film studies.')
    prep.add_argument('--force', action='store_true', help='Replace only this tool\'s own generated context/brief files.')
    prep.add_argument('--full', action='store_true', help='Return preparation diagnostics instead of the current shot.')
    import caption_edit
    import episode_commands
    import episode_edit
    import paired_edit
    import solo_edit
    solo_edit.arguments(sub.add_parser('solo', help='从一条带声视频和原稿自动对时、取材并实渲染组件。'))
    episode_commands.parsers(sub)
    paired_edit.arguments(sub.add_parser('pair', help='按口播原声剪入实录、渲染好的 UI 动作或黑曜双片时间线。'))
    caption_edit.arguments(sub.add_parser('captions', help='Locate, edit or export the saved dialogue track.'))
    view = sub.add_parser('overview', help='Show the episode duties for all submitted references.')
    view.add_argument('--project', required=True, type=Path)
    cursor = sub.add_parser('resume', help='Read the next unfinished shot from a saved episode.')
    cursor.add_argument('--project', required=True, type=Path)
    cursor.add_argument('--shot', help='Shot number or saved episode unit ID.')
    cursor.add_argument('--offset', type=int, default=0)
    cursor.add_argument('--quote-offset',type=int,default=0,help='Continue within an unusually long source sentence.')
    cursor.add_argument('--cut', type=Path)
    cursor.add_argument('--at',help='Find the saved dialogue and every active shot at this time.')
    save = sub.add_parser('save', help='Apply a revision-checked patch and return the next shot.')
    save.add_argument('--project', required=True, type=Path)
    save.add_argument('--patch', required=True, type=Path)
    validator = sub.add_parser('check', help='Check static structure, source anchors and local resources; use --production for production preflight.')
    validator.add_argument('--plan', required=True, type=Path)
    validator.add_argument('--production', '--require-production', action='store_true',
                           help='Exit nonzero unless production_ready is true. Default mode only diagnoses plan structure.')
    args = parser.parse_args(argv)
    try:
        if args.command in episode_commands.ACTIONS:
            output = episode_commands.command(args)
        elif args.command == 'recipes':
            output = recipes(args.id)
        elif args.command == 'prepare':
            if (args.project / solo_edit.STATE).exists():
                raise ValueError('这是自动单片工程，用 solo 或 resume 继续。')
            import edit_session
            if (args.project / paired_edit.STATE).exists():
                raise ValueError('这是双片工程，用 pair 或 resume 继续。')
            production = args.mode == 'production' and not args.full
            context_file = args.project / edit_session.CONTEXT
            board_file = args.project / episode_edit.STATE
            new_episode = not (args.project / edit_session.PLAN).exists()
            cached = (production and not args.force and context_file.is_file()
                      and ((args.project / edit_session.PLAN).is_file() or board_file.is_file())
                      and load_json(context_file).get('session_inputs')
                      == session_inputs(args.script, args.project, args.profile, args.presenter, args.reference, ROOT))
            if not cached:
                output = prepare(args.script, args.project, args.profile, args.force, presenter=args.presenter,
                                 reference=args.reference, mode=args.mode,
                                 script_led=(new_episode or board_file.exists()) and not args.reference)
            if args.mode == 'production' and (new_episode or board_file.exists()):
                episode_edit.initialise(args.project, args.script, args.presenter)
                if production:
                    output = episode_edit.status(args.project.resolve(),load_json(board_file))
                    if args.reference and (args.project/edit_session.PLAN).is_file():
                        # The user explicitly chose a whole film to reproduce.
                        reproduction=edit_session.resume(args.project)
                        reproduction['episode']=output
                        output=reproduction
            elif production:
                output = edit_session.resume(args.project)
        elif args.command == 'solo':
            output = solo_edit.command(args)
        elif args.command in ('resume','overview') and (args.project/solo_edit.STATE).is_file():
            folder=args.project.resolve()
            output=solo_edit.summary(folder,solo_edit.read(folder),getattr(args,'at',None))
        elif args.command == 'pair':
            output = paired_edit.command(args)
        elif args.command in ('resume', 'overview') and (args.project/paired_edit.STATE).is_file():
            folder = args.project.resolve()
            output = paired_edit.summary(folder, paired_edit.read_state(folder), getattr(args, 'at', None))
        elif args.command == 'captions':
            output = caption_edit.command(args)
        elif args.command == 'overview':
            import edit_session
            if (args.project/episode_edit.STATE).is_file():
                output=episode_edit.status(args.project.resolve(),load_json(args.project/episode_edit.STATE))
            else:output = edit_session.overview(args.project)
        elif args.command == 'resume':
            import edit_session
            if (args.project/episode_edit.STATE).is_file():
                with edit_session.plan_lock(args.project):episode_edit.ensure_project_entry(args.project)
            if args.at is not None and (args.project/caption_edit.STATE).is_file():
                output = caption_edit.edit(args.project,args.at)
                if (args.project/episode_edit.STATE).is_file():
                    try:
                        output['episode_shot'] = episode_edit.status(args.project.resolve(),load_json(args.project/episode_edit.STATE),at=args.at)
                    except ValueError as exc:
                        output['episode_shot_gap']=str(exc)
            elif (args.project/episode_edit.STATE).is_file():
                output = episode_edit.status(args.project.resolve(),load_json(args.project/episode_edit.STATE),args.shot,args.at,args.offset,args.quote_offset)
            else:
                output = caption_edit.edit(args.project,args.at) if args.at is not None else edit_session.resume(args.project,int(args.shot) if args.shot else None,args.offset,args.cut)
        elif args.command == 'save':
            import edit_session
            if (args.project/episode_edit.STATE).is_file() and not (args.project/edit_session.PLAN).is_file():
                raise ValueError('本工程按原句保存。用 choose、trial、review 更新目标镜头，resume 返回其 revision。')
            output = edit_session.save(args.project, args.patch)
        else:
            output = check(args.plan)
            output['check_mode'] = 'production-preflight' if args.production else 'structure-diagnostic'
            output['check_passed'] = output['production_ready'] if args.production else output['plan_valid']
    except (OSError, ValueError, UnicodeError, KeyError, TypeError) as exc:
        print(json.dumps({'errors': [str(exc)], 'generation_submitted': False}, ensure_ascii=False, indent=2))
        return 1
    if args.command in ('prepare','resume','save','trial','review','revise','deliver','register','finish-review'):
        intake = style_registry.collect_project_motions(args.project,output.get('confirmed_workflow'))
        if intake is not None:
            output['motion_library_update'] = intake
    small = args.command in ('resume','save','overview') or (
        args.command == 'prepare' and args.mode == 'production' and not args.full)
    if small:
        print(json.dumps(output, ensure_ascii=False, separators=(',', ':')))
    else:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    if args.command == 'solo':
        if args.check:
            return 0 if output['ready'] else 1
        return 0 if output['status'] in ('planned','collected','rendered') else 2
    if args.command == 'pair':
        if args.check and not output['ready']:
            return 1
        if not args.check and args.out and output['status'] != 'rendered':
            return 2
    return 1 if args.command == 'check' and not output['check_passed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
