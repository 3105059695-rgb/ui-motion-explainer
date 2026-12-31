"""Single Skill entry. Import rendering dependencies only when the selected route needs them."""
import argparse
import json
from pathlib import Path
import re
import sys
import fred_plan
import solo_edit
import paired_edit
import project_io

ROOT=Path(__file__).resolve().parents[1]
PLAN='narration-plan.json'


def parser():
    p=argparse.ArgumentParser(description='FredTalk · 查看实样、理解整稿、对时、找素材、剪辑和续修')
    sub=p.add_subparsers(dest='mode')
    for name,handler in [('solo',solo_edit),('pair',paired_edit)]:
        handler.arguments(sub.add_parser(name))
    for name in ('overview','options','select'):
        opts=sub.add_parser(name)
        opts.add_argument('--id',choices=list(fred_plan.guide()))
        opts.add_argument('--text','--query')
    prepare=sub.add_parser('prepare')
    prepare.add_argument('--script',type=Path,required=True)
    prepare.add_argument('--project',type=Path,required=True)
    resume=sub.add_parser('resume')
    resume.add_argument('--project',type=Path,required=True)
    resume.add_argument('--at')
    return p


def dispatch(args):
    if args.mode=='solo':
        return solo_edit.command(args)
    if args.mode=='pair':
        return paired_edit.command(args)
    if args.mode=='prepare':
        from narration_align import read_script
        folder=args.project.resolve()
        folder.mkdir(parents=True,exist_ok=True)
        text=read_script(args.script.resolve(strict=True))
        lines=[line.strip() for line in re.split(r'(?<=[。！？!?；])|\n+',text) if line.strip()]
        if not lines:
            raise ValueError('没有可分析的正文。')
        with project_io.plan_lock(folder):
            dest=folder/PLAN
            if dest.exists():
                raise ValueError('已存在规划，先用 resume 查看，换稿请另开目录。')
            if any((folder/f).exists() for f in (paired_edit.STATE,solo_edit.STATE,project_io.STATE,project_io.PLAN)):
                raise ValueError('本目录已有项目，请先 resume。')
            report=dict(status='script-only',source=project_io.digest(args.script),script=text,
                        analysis=fred_plan.analyze(lines),fred=fred_plan.look(),
                        next='对照原句查看分镜依据。拿到原声后用 solo --video … --script … --project 同一目录 对时。')
            project_io.write_atomic(dest,report)
            return dict(report,plan=str(dest))
    if args.mode=='resume':
        folder=args.project.resolve(strict=True)
        if (folder/solo_edit.STATE).is_file():
            at=project_io.milliseconds(args.at)/1000 if args.at is not None else None
            return solo_edit.summary(folder,solo_edit.read(folder),at)
        if (folder/paired_edit.STATE).is_file():
            return paired_edit.summary(folder,paired_edit.read_state(folder),args.at)
        if (folder/PLAN).is_file():
            return solo_edit.load(folder/PLAN)
        raise ValueError('未找到已保存的单片、双片或文稿。旧版独立动效工程请用原版本另存源稿。')
    result=dict(edition=(ROOT/'VERSION').read_text().strip(),preview=str(ROOT/'index.html'),**fred_plan.look())
    if getattr(args,'text',None):
        result['direction']=fred_plan.analyze([args.text])
    if getattr(args,'id',None):
        result['selected']=fred_plan.guide()[args.id]
    return result


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1]==['direct']:
        argv=argv[1:]
    if argv[:1]==['--']:
        argv=argv[1:]
    if argv and argv[0].startswith('--') and '--video' in argv:
        argv.insert(0,'solo')
    try:
        args=parser().parse_args(argv)
        result=dispatch(args)
    except (ValueError,TypeError,OSError,KeyError,ImportError,RuntimeError) as e:
        print(json.dumps(dict(status='error',message=str(e)),ensure_ascii=False),file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(result.get('ready') is False or result.get('status') in
               ('error','alignment-blocked','render-blocked','needs-material','needs-direction','missing-runtime'))


if __name__=='__main__':
    raise SystemExit(main())
