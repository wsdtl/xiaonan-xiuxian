"""判据 战斗-188｜战报资源重放

域：战斗 / 战报
规则来源：伤害、恢复、消耗事件重放终值必须与实际结算一致。
判什么：55 套正式构筑各两个种子、54 座阵法的真实战斗，逐步检查动画四资源前后值并对照实际结算。
不判什么：不以少数种子证明玩法平衡；复活战丹有专门真实路径判据。
覆盖：见 COVERS。
反例：资源静默改动或事件漏项，动画末帧只能靠结果强行补齐。
"""
COVERS = ("game/core/combat/", "static/battle-report/app.js", "data/战斗/展示/战报.json")
ALWAYS = False

import asyncio, math

import pytest
from game.core.combat import CombatBuildRef,CombatRequest,CombatantSpec,CombatReportSpec

ATTR={'力量':80,'攻击':80,'神识':80,'血气上限':5000,'气血上限':5000,'神魂上限':5000,'精神上限':2000,'防御':60,'速度':100,'命中率':100,'闪避率':10,'暴击率':20,'暴击伤害':150,'伤害加成':100,'伤害减免':10,'格挡率':20,'格挡减伤':30,'护盾上限':100,'吸血率':20,'神魂吸血率':20,'全能吸血率':10}

def replay(payload):
 units={u['id']:dict(u['start']) for u in payload['units']}
 for event in payload['events']:
  unit=units.get(event.get('target'))
  if unit is None:continue
  kind=event['type'];resource=event.get('resource','health')
  if kind in ('damage','heal','shield','resource') and 'before' in event:
   check_resource = 'shield' if kind == 'shield' else resource
   assert unit[check_resource] == pytest.approx(event['before']), event
  if kind == 'formation_impact' and not event['hit_formation']:
   assert unit['health'] == pytest.approx(event['before']), event
   assert unit['soul'] == pytest.approx(event['soul_before']), event

  if kind=='damage':
   unit['shield']=max(0,unit['shield']-event.get('shield_absorbed',0))
   unit[resource]=event.get('after',max(0,unit[resource]-event['value']))
  elif kind in ('heal','shield'):
   if kind=='shield':resource='shield'
   unit[resource]=event.get('after',unit[resource]+event['value'])
  elif kind=='revive':unit.update(health=event['value'],soul=event['soul'],spirit=event['spirit'])
  elif kind=='resource':unit[resource]=event['after']
  elif kind=='unit_down':unit['spirit']=0
  elif kind=='formation_impact' and not event['hit_formation']:
   unit['health']=event['after'];unit['soul']=event['soul_after']
 return units

@pytest.mark.parametrize("seed", [123, 456])
def test_replay_all_builds(services, seed):
 core=services.core;issues=[];coverage={}
 for number,build in core.data.entities('构筑').items():
  refs=tuple(CombatBuildRef(category,cid,f'{category}:{cid}',i) for category in ('功法','真意') for i,cid in enumerate(build[category],1))
  a=CombatantSpec(id='left',name='left',attributes=ATTR,health=5000,soul=5000,spirit=2000,level=30,build=refs,attack_ratio=1,soul_ratio=1)
  b=CombatantSpec(id='right',name='right',attributes={**ATTR,'速度':90},health=5000,soul=5000,spirit=2000,level=30,attack_ratio=1,soul_ratio=1)
  result=asyncio.run(core.combat.execute(CombatRequest((a,),(b,),seed=seed,action_limit=20,report=CombatReportSpec())))
  _,view=core.combat.build_report_view(result.report);payload=view['animation'];units=replay(payload)
  coverage[number]=sorted({event['type'] for event in payload['events']})
  for outcome in (*result.left_results,*result.right_results):
   for resource,attr in [('health','health'),('soul','soul'),('spirit','spirit'),('shield','shield')]:
    if not math.isclose(units[outcome.id][resource],getattr(outcome,attr),abs_tol=1e-6):issues.append({'构筑':number,'单位':outcome.id,'资源':resource,'重放':units[outcome.id][resource],'结果':getattr(outcome,attr)})
 assert len(coverage) == 55
 assert not issues, issues

from game.core.combat import CombatFormationSpec

def test_formations_replay(services):
 core=services.core;issues=[]
 for number in core.data.entities('阵法'):
  attrs={**ATTR,'力量':10,'血气上限':100000,'气血上限':100000,'神魂上限':100000,'吸血率':0,'全能吸血率':0,'神魂吸血率':0}
  a=CombatantSpec(id='left',name='left',attributes=attrs,health=100000,soul=100000,spirit=2000,attack_ratio=1)
  b=CombatantSpec(id='right',name='right',attributes=attrs,health=100000,soul=100000,spirit=2000,attack_ratio=1)
  result=asyncio.run(core.combat.execute(CombatRequest((a,),(b,),seed=13,action_limit=20,report=CombatReportSpec(),left_formations=(CombatFormationSpec(number,'黄品',position=0,target_policy='前排'),))))
  _,view=core.combat.build_report_view(result.report);units=replay(view['animation'])
  current={u['id']:dict(u['start']) for u in view['animation']['units']}
  for ev in view['animation']['events']:
   unit=current.get(ev.get('target'))
   if unit is None:continue
   kind=ev['type'];field=ev.get('resource','health')
   if kind in ('damage','heal','shield','resource'):
    if kind=='shield':field='shield'
    if 'before' in ev and abs(unit[field]-ev['before'])>1e-6:issues.append([number,'顺序',kind,field,unit[field],ev['before']])
    if 'after' in ev:unit[field]=ev['after']
    if kind=='damage':unit['shield']-=ev.get('shield_absorbed',0)
   elif kind=='formation_impact' and not ev['hit_formation']:
    if abs(unit['health']-ev['before'])>1e-6:issues.append([number,'顺序','阵法',unit['health'],ev['before']])
    unit['health']=ev['after'];unit['soul']=ev['soul_after']
   elif kind=='unit_down':unit['spirit']=0
   elif kind=='revive':unit.update(health=ev['value'],soul=ev['soul'],spirit=ev['spirit'])

  for outcome in (*result.left_results,*result.right_results):
   for field in ('health','soul','spirit','shield'):
    if abs(units[outcome.id][field]-getattr(outcome,field))>1e-6:issues.append([number,outcome.id,field,units[outcome.id][field],getattr(outcome,field)])
 assert not issues, issues
