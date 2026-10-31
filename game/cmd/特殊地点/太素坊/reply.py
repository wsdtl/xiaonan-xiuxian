from game.features.fanben import FanbenFeature, FanbenResult
from game.features.yixing import YixingFeature, YixingResult
from message import DocumentMessage, M
from ...presentation import error_document


def result(feature: YixingFeature, value: YixingResult) -> DocumentMessage:
    return (
        M.document()

        .section(value.name, icon="game.role")
        .line(M.status("易形完成", tone="positive"))
        .row(
            ("原性别", value.gender_before),
            ("现性别", M.text(value.gender_after, tone="emphasis")),
        )
        .small(feature.copy("结算", "完成"))
        .build()
    )


def error(feature: YixingFeature, message: str) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(        feature.copy("错误", "标题"), "game.pin_doc", "易形失败", message, tone="danger"
    )


def fanben_result(feature: FanbenFeature, value: FanbenResult) -> DocumentMessage:
    return (
        M.document()

        .section(value.name, icon="game.role")
        .line(M.status("返本完成", tone="positive"))
        .row(
            (
                "原种族",
                M.command(value.race_before, f"种族 {value.race_before}"),
            ),
            (
                "现种族",
                M.command(value.race_after, f"种族 {value.race_after}"),
            ),
        )
        .small(
            feature.copy(
                "结算",
                "完成",
                {
                    "人物": value.name,
                    "丹药": value.medicine_name,
                    "原种族": value.race_before,
                    "新种族": value.race_after,
                },
            )
        )
        .build()
    )


def fanben_error(feature: FanbenFeature, message: str) -> DocumentMessage:
    return (
        M.document()
        .section(feature.copy("错误", "标题"), icon="game.pin_doc")
        .line(M.status("返本失败", tone="danger"), " ", message)
        .build()
    )
