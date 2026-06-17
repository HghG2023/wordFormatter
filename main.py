import asyncio
import json
import os
from pathlib import Path
import time
from FileProcess import DocxExtractor, DocumentModeDetector, PDFConverter
from FormatProcess import StyleApplier
from FormatProcess.post_processor import DocumentPostProcessor
from RenderProcess import build_render_tree_from_file, legacy_mapping_from_render_tree, render_to_docx
from StructuralAnalysis import structuralmatch
from StructuralAnalysis.build_tree import build_document_tree_from_file
from StructuralAnalysis.matcher import rule_only_decider
from core import *
from core.path_manager import PathManager
from core.logger import PipelineLogger, get_logger


logger = get_logger("Pipeline")


def process_document(file_path: str, output_json_path: str):
    logger.info("开始解析文档: %s", file_path)
    try:
        with DocxExtractor(file_path) as extractor:
            snapshot = extractor.extract_snapshot()
    except Exception as e:
        logger.error("解析文档失败: %s", str(e))
        return

    mode = DocumentModeDetector.detect(snapshot)
    snapshot.metadata.mode = mode

    result_dict = snapshot.to_dict()
    with open(output_json_path, 'w', encoding='utf-8') as f:
        json.dump(result_dict, f, ensure_ascii=False, indent=2)

    logger.info("解析完成！文档模式: [%s], %d 段落, %d 表格, %d 图片",
                mode, snapshot.metadata.total_paragraphs,
                snapshot.metadata.total_tables,
                snapshot.metadata.total_images)


def recognize_document(file_path: str, output_json_file: str):
    return structuralmatch(file_path, output_json_file)


async def run_test(inputfilepath):
    PipelineLogger.set_stage("初始化")
    INPUT_FILE = Path(inputfilepath) if not isinstance(inputfilepath, Path) else inputfilepath

    INPUT_FILE = INPUT_FILE.resolve()
    timestamp_str = get_11digit_timestamp()
    logger.info("========== 开始处理文档: %s ==========", INPUT_FILE.name)

    EXTRACT_FILE = PathManager.output_path(INPUT_FILE, "extract", timestamp_str)
    RECOGNIZE_FILE = PathManager.output_path(INPUT_FILE, "recognize", timestamp_str)
    TREE_FILE = PathManager.output_path(INPUT_FILE, "tree", timestamp_str)
    RENDER_FILE = PathManager.output_path(INPUT_FILE, "render", timestamp_str)
    RENDER_REPORT_FILE = PathManager.output_path(INPUT_FILE, "render_report", timestamp_str)
    RENDER_ERRORS_FILE = PathManager.output_path(INPUT_FILE, "render_errors", timestamp_str)
    RENDER_PROFILE_FILE = PathManager.get("render_profile")
    TAMPLATE_FILE = PathManager.get("tamplate_docx")

    # 阶段1：提取文档
    PipelineLogger.set_stage("提取")
    if INPUT_FILE.exists():
        logger.info("阶段1: 提取文档开始")
        process_document(str(INPUT_FILE), str(EXTRACT_FILE))
        time.sleep(1)
        if wait_for_file_ready(EXTRACT_FILE):
            logger.info("提取文件已就绪: %s", EXTRACT_FILE.name)
        else:
            logger.warning("提取文件可能未完全写入: %s", EXTRACT_FILE.name)
    else:
        logger.error("找不到输入文件: %s", INPUT_FILE)
        return

    # 阶段2：识别结构
    PipelineLogger.set_stage("识别")
    if EXTRACT_FILE.exists():
        logger.info("阶段2: 结构识别开始")
        await structuralmatch(str(EXTRACT_FILE), str(RECOGNIZE_FILE))
        time.sleep(1)
        if wait_for_file_ready(RECOGNIZE_FILE):
            logger.info("识别文件已就绪: %s", RECOGNIZE_FILE.name)
        else:
            logger.warning("识别文件可能未完全写入: %s", RECOGNIZE_FILE.name)
    else:
        logger.error("提取文件不存在，无法进行识别")
        return

    # 阶段3：格式化文档（段落样式）
    PipelineLogger.set_stage("格式化")
    PipelineLogger.set_stage("BuildTree")
    if RECOGNIZE_FILE.exists():
        logger.info("Stage 3: DocumentTree build started")
        build_document_tree_from_file(str(RECOGNIZE_FILE), str(TREE_FILE))
        if wait_for_file_ready(TREE_FILE):
            logger.info("DocumentTree file is ready: %s", TREE_FILE.name)
        else:
            logger.warning("DocumentTree file may not be fully written: %s", TREE_FILE.name)
    else:
        logger.warning("Recognize file does not exist; skipped DocumentTree build")

    PipelineLogger.set_stage("BuildRenderTree")
    if TREE_FILE.exists():
        logger.info("Stage 4: RenderTree build started")
        build_render_tree_from_file(str(TREE_FILE), str(RENDER_PROFILE_FILE), str(RENDER_FILE))
        if wait_for_file_ready(RENDER_FILE):
            logger.info("RenderTree file is ready: %s", RENDER_FILE.name)
        else:
            logger.warning("RenderTree file may not be fully written: %s", RENDER_FILE.name)
    else:
        logger.warning("DocumentTree file does not exist; skipped RenderTree build")

    PipelineLogger.set_stage("Format")
    output_docx = None
    if RECOGNIZE_FILE.exists():
        logger.info("阶段3: 段落样式应用开始")
        STYLED_FILE = PathManager.output_path(INPUT_FILE, "styled", timestamp_str)
        rendered_by_word_renderer = False
        if RENDER_FILE.exists():
            try:
                output_docx = render_to_docx(
                    str(RENDER_FILE),
                    str(INPUT_FILE),
                    str(STYLED_FILE),
                    report_path=str(RENDER_REPORT_FILE),
                    errors_path=str(RENDER_ERRORS_FILE),
                )
                rendered_by_word_renderer = True
                logger.info("WordRenderer completed: %s", output_docx)
            except Exception as e:
                logger.warning("WordRenderer failed; falling back to legacy StyleApplier: %s", e)

        if not rendered_by_word_renderer:
            with StyleApplier(str(INPUT_FILE), str(TAMPLATE_FILE)) as applier:
                applier.copy_template_styles(style_names=[v[0] for v in load_styles().values()])
                if RENDER_FILE.exists():
                    mapping = legacy_mapping_from_render_tree(read_json(str(RENDER_FILE)))
                else:
                    mapping = read_json(str(RECOGNIZE_FILE))
                    if isinstance(mapping, dict) and 'paragraphs' in mapping:
                        mapping = mapping['paragraphs']
                applier.apply_paragraph_styles_V3(mapping)
                output_docx = applier.save_and_cleanup(str(STYLED_FILE))
        logger.info("段落样式应用完成: %s", output_docx)

    # 阶段4：后处理表格和图片格式
    PipelineLogger.set_stage("后处理")
    if output_docx and os.path.exists(str(output_docx)):
        logger.info("阶段4: 表格/图片后处理开始")
        with DocumentPostProcessor(str(output_docx)) as processor:
            processor.format_tables(str(PathManager.get("table_preset")))
            processor.format_images(str(PathManager.get("image_preset")))
        logger.info("后处理完成: %s", output_docx)

    # 阶段5：输出 PDF
    PipelineLogger.set_stage("PDF 输出")
    if output_docx and os.path.exists(str(output_docx)):
        try:
            pdf_path = PathManager.output_path(INPUT_FILE, "pdf", timestamp_str)
            logger.info("阶段5: PDF 转换开始")
            with PDFConverter(str(output_docx), str(pdf_path)) as conv:
                conv.docx_to_pdf()
            logger.info("PDF 已生成: %s", pdf_path)
        except Exception as e:
            logger.warning("PDF 转换失败（可忽略）: %s", e)

    PipelineLogger.set_stage("完成")
    logger.info("========== 全部完成 ==========")

    summary = PipelineLogger.get_summary()
    logger.info("运行汇总: INFO=%d, WARN=%d, FAIL=%d",
                summary.get("info", 0),
                summary.get("warning", 0),
                summary.get("error", 0))

    return output_docx


if __name__ == "__main__":
    PipelineLogger.init(log_dir=str(Path(__file__).resolve().parent / "output" / "logs"))
    PathManager.init(root=Path(__file__).resolve().parent)

    inputfilepath = PathManager.get("test_dir", "研究案例_测试文档_无格式.docx")
    start_time = time.time()
    asyncio.run(run_test(inputfilepath=inputfilepath))
    end_time = time.time()
    total_time = end_time - start_time
    minutes = int(total_time / 60)
    seconds = int(total_time - minutes * 60)
    logger.info("总耗时: %d min %d s", minutes, seconds)
