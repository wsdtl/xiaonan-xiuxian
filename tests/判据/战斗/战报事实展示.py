"""判据 战斗-195｜战报事实展示

域：战斗 / 战报页面
规则来源：页面只重放服务端事实，资源终值与真实战果一致，不凭行动号猜测施放。
判什么：真实资源转移战丹、控制跳过、零行动终局，真实页面脚本的资源与状态重放。
不判什么：不判头像、立绘、平衡或玩法奖励数值。
覆盖：见 COVERS。
反例：Python模拟重放通过，真实页面却忽略资源变化；开场或眩晕被显示为普攻。
"""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec

COVERS = ("game/core/combat/", "game/features/zhanbao/", "static/battle-report/", "data/战斗/展示/战报.json")
ALWAYS = False

ROOT = Path(__file__).resolve().parents[3]


def _unit(uid, **kwargs):
    fields = dict(id=uid, name=uid, attributes={"力量":20,"血气上限":1000,
        "气血上限":1000,"神魂上限":1000,"精神上限":1000,"速度":100,
        "命中率":100,"防御":0,"普通攻击威力":100},
        health=1000, soul=1000, spirit=1000, attack_ratio=1)
    fields.update(kwargs)
    return CombatantSpec(**fields)


def _battle(core, left, right, limit=1):
    result=asyncio.run(core.combat.execute(CombatRequest(tuple(left),tuple(right),
        seed=9, action_limit=limit, report=CombatReportSpec())))
    _, view=core.combat.build_report_view(result.report)
    return result, view["animation"]


def _page_replay(payload):
    node=shutil.which("node")
    if node is None:
        pytest.skip("页面脚本执行判据需要 Node.js；真实 Edge 页面另行验收")
    script=(ROOT/"static/battle-report/app.js").read_text(encoding="utf-8")
    assert script.count("boot();")==1
    script=script.replace("boot();", "")
    harness = r'''
const fs=require("fs"), vm=require("vm");
const input=JSON.parse(fs.readFileSync(0,"utf8"));
const document={getElementById(){return null;},addEventListener(){}};
const box={document,location:{search:""},URLSearchParams,console,setTimeout,clearTimeout,
  requestAnimationFrame(){return 0;},cancelAnimationFrame(){}};
vm.createContext(box);
vm.runInContext(input.script,box);
box.payload=input.payload;
const result=vm.runInContext(`
state.payload=payload;
state.ui={stage:{querySelector(){return null;},querySelectorAll(){return [];}}};
resetVisual();
for(const event of payload.events) applyEvent(event,true);
JSON.stringify(Object.fromEntries(state.units));`,box);
process.stdout.write(result);
'''
    done=subprocess.run([node,"-e",harness],input=json.dumps({"script":script,"payload":payload},ensure_ascii=False),
        capture_output=True,text=True,encoding="utf-8",cwd=ROOT,timeout=30)
    assert done.returncode==0, done.stderr
    return json.loads(done.stdout)


def test_real_resource_transfer_replays_in_page_script(services):
    core=services.core
    pill=core.medicine.prepared_status(core.medicine.battle("120069","01"))
    result,payload=_battle(core,[_unit("receiver",spirit=400,prepared_statuses=(pill,),
        attributes={**_unit("x").attributes,"速度":1})],[_unit("donor")])
    assert any(e["type"]=="resource" for e in payload["events"])
    units=_page_replay(payload)
    for outcome in (*result.left_results,*result.right_results):
        for key in ("health","soul","spirit","shield"):
            assert units[outcome.id][key]==pytest.approx(getattr(outcome,key)), (outcome.id,key)


def test_initial_dead_battle_does_not_invent_an_action(services):
    result,payload=_battle(services.core,[_unit("dead",health=0)],[_unit("alive")])
    assert result.actions==0
    assert not [e for e in payload["events"] if e["type"]=="action"]
    assert payload["events"][-1]["winner"]==result.winner_side


def test_stun_skip_keeps_reason_without_inventing_attack(services):
    status={"名称":"眩晕","控制类型":"眩晕","类别":"负面","是否控制":True,
        "持续单位":"状态承受者行动","剩余行动":1}
    result,payload=_battle(services.core,[_unit("stunned",statuses=(status,))],[_unit("target")])
    assert any(e.kind=="行动跳过后" for e in result.events)
    assert not [e for e in payload["events"] if e["type"]=="action" and e["actor"]=="stunned"]
    assert any(e.get("kind")=="行动跳过后" and e.get("text") for e in payload["events"])


def test_initial_control_is_displayed_as_control_with_duration(services):
    status={"名称":"沉默","控制类型":"沉默","类别":"负面","是否控制":True,
        "持续单位":"状态承受者行动","剩余行动":3}
    _,payload=_battle(services.core,[_unit("controlled",statuses=(status,))],[_unit("target")])
    shown=next(u for u in payload["units"] if u["id"]=="controlled")["statuses"][0]
    assert shown["category"]=="控制"
    assert shown["duration"]==3


def test_same_name_instances_survive_independent_expiry_in_page(services):
    statuses=tuple({"名称":"灵力印记","类别":"正面","来源":source,
        "构筑实例":source,"持续单位":"状态承受者行动","剩余行动":turns}
        for source,turns in (("first",1),("second",3)))
    result,payload=_battle(services.core,[_unit("owner",statuses=statuses)],[_unit("target")])
    assert len(result.left.statuses)==1
    units=_page_replay(payload)
    assert len(units["owner"]["statuses"])==1
    assert units["owner"]["statuses"][0]["duration"]==2


def test_failed_cast_and_response_facts_keep_order_and_reason(services,monkeypatch):
    from game.core.combat.models import Skill
    core=services.core
    engine=core.combat._require_engine()
    build=engine._build_fighter
    def prepared(snapshot):
        fighter=build(snapshot)
        if fighter.id=="caster":
            fighter.skills=[Skill("probe","边界核对技能",spirit_cost=25,
                effects=({"能力":"造成伤害","数值":100},))]
            fighter.passives.append({"节点":{"能力":"监听事件","事件":"技能施放前",
                "响应ID":100,"响应方式":"事件窗口","每场战斗最多触发":1,
                "效果":[{"能力":"取消事件"}]},"监听键":"cancel-probe","来源类别":"真意"})
        return fighter
    monkeypatch.setattr(engine,"_build_fighter",prepared)
    result,payload=_battle(core,[_unit("caster")],[_unit("target")])
    failures=[e for e in result.events if e.kind in {"响应跳过","技能施放失败后"}]
    assert failures
    for failure in failures:
        visible=[e for e in payload["events"] if e.get("kind")==failure.kind]
        assert visible and any(str(failure.values["原因"]) in e["text"] for e in visible)
    original=[e["source_seq"] for e in payload["events"] if "source_seq" in e]
    assert original==sorted(original) and len(set(original))==len(original)
    times=[e["t"] for e in payload["events"]]
    assert times==sorted(times)
    units=_page_replay(payload)
    assert units["caster"]["spirit"]==result.left.spirit==975
    assert units["target"]["health"]==result.right.health==1000


def test_every_visible_raw_event_has_a_projected_fact(services):
    result,payload=_battle(services.core,[_unit("actor")],[_unit("target")],limit=3)
    mapped={e["source_seq"]:e for e in payload["events"] if "source_seq" in e}
    for raw in result.report["events"]:
        if raw["compact_visible"] and raw["kind"]!="战斗开始":
            assert raw["sequence"] in mapped, raw["kind"]
            assert mapped[raw["sequence"]]["text"]
    assert len([e for e in payload["events"] if e["type"]=="battle_end"])==1
    assert payload["battle"]["result"]==payload["events"][-1]["winner"]


def test_report_feature_rebuilds_the_same_facts_from_stored_report(services):
    import time
    from datetime import datetime,UTC
    core=services.core
    result,payload=_battle(core,[_unit("actor")],[_unit("target")])
    feature=services.features.zhanbao
    feature._battle_log.save(report_id="report-fact-probe",kind="切磋",
        participants=("actor","target"),finished_at=datetime.now(UTC).isoformat(),
        finished_timestamp=time.time(),report_json=json.dumps({"战报":result.report},ensure_ascii=False))
    first=asyncio.run(feature.view("report-fact-probe"))
    assert first==payload
    first["battle"]["result"]="changed"
    assert asyncio.run(feature.view("report-fact-probe"))==payload


def test_direct_skill_shield_lifesteal_and_recovery_replay_in_page(services,monkeypatch):
    from game.core.combat.models import Skill
    core=services.core
    engine=core.combat._require_engine()
    build=engine._build_fighter
    def prepared(snapshot):
        fighter=build(snapshot)
        if fighter.id=="caster":
            fighter.skills=[Skill("resources","资源核对技能",spirit_cost=40,effects=(
                {"能力":"恢复资源","资源":"血气","数值":50,"目标":"自身"},
                {"能力":"造成伤害","数值":100,"能否暴击":False,"能否格挡":False},
                {"能力":"恢复资源","资源":"护盾","数值":20,"目标":"自身"},
                {"能力":"添加状态","状态":{"控制类型":"沉默","剩余行动":2},"目标":"当前目标"},
            ))]
        return fighter
    monkeypatch.setattr(engine,"_build_fighter",prepared)
    result,payload=_battle(core,[_unit("caster",health=500,spirit=700,
        attributes={**_unit("x").attributes,"吸血率":20,"护盾上限":100})],
        [_unit("target",shield=30,attributes={**_unit("x").attributes,"护盾上限":100})])
    kinds={event["type"] for event in payload["events"]}
    assert {"damage","heal","shield","resource","status_add"}<=kinds
    added=next(event for event in payload["events"] if event["type"]=="status_add")
    assert added["category"]=="控制"
    units=_page_replay(payload)
    for outcome in (*result.left_results,*result.right_results):
        for key in ("health","soul","spirit","shield"):
            assert units[outcome.id][key]==pytest.approx(getattr(outcome,key))


def test_real_revival_replays_all_three_resources_in_page(services):
    core=services.core
    pill=core.medicine.prepared_status(core.medicine.battle("120023","01"))
    killer=_unit("killer",attributes={**_unit("x").attributes,"力量":100000,"速度":300},
        tactic=({"行动":"普通攻击","目标":{"能力":"选择目标","范围":"敌方",
            "排序":["血气比例从低到高"],"数量":1}},))
    result,payload=_battle(core,[killer],[_unit("victim",health=1),
        _unit("support",counts_for_victory=False,prepared_statuses=(pill,))])
    revive=next(event for event in payload["events"] if event["type"]=="revive")
    assert revive["source"]=="support"
    units=_page_replay(payload)
    revived=result.right_results[0]
    assert not units[revived.id]["dead"]
    for key in ("health","soul","spirit","shield"):
        assert units[revived.id][key]==pytest.approx(getattr(revived,key))


def test_report_capture_preserves_result_and_random_sequence(services):
    from dataclasses import replace
    from game.core.combat import CombatBuildRef
    core=services.core
    build=next(iter(core.data.entities("构筑").values()))
    refs=tuple(CombatBuildRef(category,number,f"{category}:{number}",index)
        for category in ("功法","真意") for index,number in enumerate(build[category],1))
    command=CombatRequest((_unit("actor",build=refs),),(_unit("target"),),seed=19,action_limit=5)
    plain=asyncio.run(core.combat.execute(command))
    reported=asyncio.run(core.combat.execute(replace(command,report=CombatReportSpec())))
    assert plain.left_results==reported.left_results
    assert plain.right_results==reported.right_results
    assert (plain.actions,plain.winner_side,plain.draw)==(reported.actions,reported.winner_side,reported.draw)
