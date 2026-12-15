"""Gerador do Relatório PDF Forense com metadados completos do Apêndice A (REQ 14)."""
from dataclasses import dataclass
import io
from typing import List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


@dataclass(frozen=True)
class ArtifactReportItem:
    tipo: str
    nome_arquivo: str
    tamanho_bytes: int
    sha256_hash: str
    captured_at: str
    image_bytes: Optional[bytes] = None


@dataclass(frozen=True)
class ForensicReportData:
    record_id: str
    correlation_id: str
    titulo: str
    url_alvo: str
    organizacao_nome: str
    tenancy_mode: str
    responsavel_nome: str
    responsavel_cpf: str
    responsavel_oab: Optional[str]
    data_hora_inicio: str
    data_hora_fim: str
    duracao_formatada: str
    detalhes_resumo: str
    manifest_sha256: str
    tsa_server_url: str
    tsa_stamped_at_utc: str
    tsa_token_preview: str
    artefatos: List[ArtifactReportItem]


class ForensicReportGenerator:
    """Responsável exclusivamente por construir o PDF forense antes da assinatura PAdES."""

    def generate(self, data: ForensicReportData) -> bytes:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=16 * mm,
            rightMargin=16 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
            title=f"Relatório Forense Veridt - {data.record_id}",
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "VeridtTitle",
            parent=styles["Heading1"],
            fontSize=16,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=4,
        )
        subtitle_style = ParagraphStyle(
            "VeridtSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            textColor=colors.HexColor("#475569"),
            spaceAfter=12,
        )
        section_style = ParagraphStyle(
            "VeridtSection",
            parent=styles["Heading2"],
            fontSize=11,
            textColor=colors.HexColor("#0F172A"),
            spaceBefore=10,
            spaceAfter=6,
        )
        mono_style = ParagraphStyle(
            "VeridtMono",
            parent=styles["Code"],
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#1E293B"),
        )

        story = [
            Paragraph("VERIDT — RELATÓRIO TÉCNICO DE CADEIA DE CUSTÓDIA DIGITAL", title_style),
            Paragraph(
                "Documento gerado automaticamente com integridade SHA-256, preservação WORM, "
                "Carimbo do Tempo RFC 3161 e Assinatura Digital PAdES (ADR-006 / ADR-016 / ADR-020).",
                subtitle_style,
            ),
            Paragraph("1. Identificação do Registro e Cadeia de Custódia", section_style),
        ]

        oab_texto = f" | OAB: {data.responsavel_oab}" if data.responsavel_oab else ""
        meta_rows = [
            ["ID do Registro:", data.record_id, "Correlation ID:", data.correlation_id or "N/A"],
            ["Organização:", data.organizacao_nome, "Isolamento:", data.tenancy_mode],
            [
                "Responsável:",
                f"{data.responsavel_nome} (CPF: {data.responsavel_cpf}{oab_texto})",
                "Resumo:",
                data.detalhes_resumo,
            ],
            ["Título do Registro:", data.titulo, "Duração Total:", data.duracao_formatada],
            ["Data/Hora Início:", data.data_hora_inicio, "Data/Hora Fim:", data.data_hora_fim],
            ["URL Alvo Capturada:", Paragraph(data.url_alvo, styles["Normal"]), "", ""],
        ]

        meta_table = Table(meta_rows, colWidths=[34 * mm, 58 * mm, 30 * mm, 56 * mm])
        meta_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                    ("BACKGROUND", (2, 0), (2, 4), colors.HexColor("#F1F5F9")),
                    ("SPAN", (1, 5), (3, 5)),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTNAME", (2, 0), (2, 4), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(meta_table)

        story.append(Paragraph("2. Selagem Criptográfica e Carimbo do Tempo (RFC 3161)", section_style))
        seal_rows = [
            ["Hash SHA-256 do Manifesto:", Paragraph(data.manifest_sha256, mono_style)],
            ["Autoridade TSA (RFC 3161):", data.tsa_server_url],
            ["Data/Hora Carimbo (UTC):", data.tsa_stamped_at_utc],
            ["Token TSR (Base64 parcial):", Paragraph(data.tsa_token_preview, mono_style)],
        ]
        seal_table = Table(seal_rows, colWidths=[48 * mm, 130 * mm])
        seal_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#ECFDF5")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#A7F3D0")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(seal_table)

        story.append(Paragraph("3. Inventário de Artefatos Preservados (SHA-256 na Origem)", section_style))
        art_rows = [["Tipo", "Arquivo", "Tamanho", "Capturado em", "SHA-256"]]
        for item in data.artefatos:
            art_rows.append(
                [
                    item.tipo,
                    item.nome_arquivo,
                    f"{item.tamanho_bytes:,} B",
                    item.captured_at,
                    Paragraph(item.sha256_hash, mono_style),
                ]
            )

        art_table = Table(art_rows, colWidths=[24 * mm, 44 * mm, 22 * mm, 30 * mm, 58 * mm])
        art_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(art_table)

        screenshots = [a for a in data.artefatos if a.tipo == "SCREENSHOT" and a.image_bytes]
        if screenshots:
            story.append(Paragraph("4. Prévia das Capturas de Tela Registradas", section_style))
            for shot in screenshots:
                story.append(
                    Paragraph(
                        f"<b>{shot.nome_arquivo}</b> — SHA-256: <font face='Courier'>{shot.sha256_hash}</font>",
                        styles["Normal"],
                    )
                )
                story.append(Spacer(1, 3 * mm))
                img = RLImage(io.BytesIO(shot.image_bytes), width=155 * mm, height=88 * mm, kind="proportional")
                story.append(img)
                story.append(Spacer(1, 5 * mm))

        doc.build(story)
        return buffer.getvalue()