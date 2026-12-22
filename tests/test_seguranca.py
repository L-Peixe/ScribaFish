"""O que vem de fora (call, IA, meta.json numa pasta compartilhada, pasta de um repositório)
não vira arquivo aberto, programa rodado, nome no zip nem HTML na tela.

Roda sem áudio e sem tela: python -m unittest tests.test_seguranca
"""

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scriba import ai, diagnostics as dg, meetings_index, notes, pasta_clientes, plat, retention, util  # noqa: E402


def _config(**output):
    from scriba import config

    base = config.Config(*(cls() for cls in (
        config.Detection, config.Audio, config.Whisper, config.Diarization, config.Summary,
        config.Ui, config.Output, config.Timesheet)))
    import dataclasses

    return dataclasses.replace(base, output=config.Output(**output))


class _Pastas(unittest.TestCase):
    """APP_DIR e a pasta de gravações antiga numa pasta temporária."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="scriba_seg_", ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name).resolve()
        self.app = self.tmp / "app"
        self.nova = self.app / "gravacoes"
        self.antiga = self.tmp / "temp" / "scribadev" / "gravacoes"
        self.nova.mkdir(parents=True)
        self.antiga.mkdir(parents=True)
        self.notas = self.tmp / "notas"
        self.notas.mkdir()
        (self.app / "config.toml").write_text("", encoding="utf-8")
        self.cfg = _config(export_dir=str(self.notas))
        for alvo, valor in (("scriba.util.APP_DIR", self.app),
                            ("scriba.util.LOGS_DIR", self.app / "logs"),
                            ("scriba.util.CONFIG_PATH", self.app / "config.toml"),
                            ("scriba.speakers.STORE_PATH", self.app / "speakers.json")):
            self._troca(alvo, valor)
        self._troca("scriba.plat.default_recordings_dir", lambda: self.nova)
        self._troca("scriba.plat.legacy_recordings_dirs", lambda: [self.antiga])
        self._troca("scriba.config.load", lambda *a, **k: self.cfg)

    def _troca(self, alvo, valor):
        p = mock.patch(alvo, valor)
        p.start()
        self.addCleanup(p.stop)

    def gravacao(self, raiz, nome="2026/12/01/10-00", **meta):
        pasta = raiz / nome
        pasta.mkdir(parents=True)
        (pasta / "meta.json").write_text(json.dumps(
            {"status": "done", "started_at": "2026-12-01T10:00:00", **meta}, ensure_ascii=False), encoding="utf-8")
        return pasta


class GravacoesAntigas(_Pastas):
    def test_novas_na_pasta_do_usuario_e_antigas_ainda_achadas(self):
        a, b = self.gravacao(self.nova), self.gravacao(self.antiga, "2026/11/01/09-00")
        self.assertEqual(self.cfg.output.resolved_recordings_dir(), self.nova)
        self.assertEqual({p.parent for p in util.iter_metas(self.nova)}, {a, b})
        achadas = notes.scan_meetings_by_status(self.nova, ("done",))
        self.assertEqual({m["folder"] for m in achadas}, {str(a), str(b)})
        self.assertEqual(meetings_index.reindex(self.nova), 2)

    def test_pasta_escolhida_pela_pessoa_nao_puxa_a_antiga(self):
        self.gravacao(self.antiga)
        self.assertEqual(util.iter_metas(self.tmp / "minha"), [])

    def test_retencao_na_antiga_nao_sobe_alem_dela(self):
        self.gravacao(self.antiga, "2020/01/01/09-00", started_at="2020-01-01T09:00:00")
        self.assertEqual(len(retention.purge_old_recordings(self.cfg)), 1)
        self.assertTrue(self.antiga.is_dir())


class CaminhosDoMeta(_Pastas):
    def test_nota_exportada_so_dentro_da_pasta_de_notas(self):
        pasta = self.gravacao(self.antiga)
        boa = str(self.notas / "2026-12-01_10-00_reuniao.md")
        self.assertEqual(util.exported_note(pasta, {"export_path": boa}), boa)
        for ruim in (str(self.tmp / "outro.md"), str(self.notas / "x.exe"), str(self.notas / ".." / "outro.md"),
                     r"\\servidor\pasta\x.md", "//servidor/pasta/x.md"):
            with self.subTest(ruim):
                self.assertEqual(util.exported_note(pasta, {"export_path": ruim}), "")

    def test_recusada_cai_no_notas_da_propria_gravacao(self):
        pasta = self.gravacao(self.antiga)
        (pasta / "notas.md").write_text("# x", encoding="utf-8")
        self.assertEqual(util.exported_note(pasta, {"export_path": str(self.tmp / "outro.md")}),
                         str(pasta / "notas.md"))

    def test_gravacao_da_pasta_do_app_aceita_nota_de_pasta_antiga(self):
        nota = str(self.tmp / "Documentos" / "x_reuniao.md")
        self.assertEqual(util.exported_note(self.gravacao(self.nova), {"export_path": nota}), nota)

    def test_editar_e_indexar_nao_alcancam_arquivo_de_fora(self):
        alvo = self.tmp / "outro.md"
        meu = "---\ntitulo: Meu\n---\n\n# Meu\n"
        alvo.write_text(meu, encoding="utf-8")
        pasta = self.gravacao(self.antiga, title="T", export_path=str(alvo))
        (pasta / "notas.md").write_text("---\ntitulo: T\n---\n\n# T\n", encoding="utf-8")
        notes.update_note_meta(pasta, title="Novo")
        self.assertEqual(alvo.read_text(encoding="utf-8"), meu)
        meetings_index.index_meeting(pasta)
        self.assertEqual([m["export_path"] for m in meetings_index.search(status="done")], [str(pasta / "notas.md")])

    def test_audio_so_pelo_nome(self):
        pasta = self.gravacao(self.antiga)
        (pasta / "mic.wav").write_bytes(b"x")
        fora = self.tmp / "fora.wav"
        fora.write_bytes(b"x")
        self.assertEqual(util.stream_file(pasta, {"file": "mic.wav"}), pasta / "mic.wav")
        self.assertEqual(util.stream_file(pasta, {"file": "mic.opus"}), pasta / "mic.wav")
        for ruim in (str(fora), "../../../../../../../fora.wav"):
            self.assertIsNone(util.stream_file(pasta, {"file": ruim}))


class ClaudeNaPastaDoApp(_Pastas):
    def test_resumo_nao_roda_na_pasta_da_gravacao(self):
        pasta = self.gravacao(self.antiga)
        with mock.patch("scriba.util.claude_command", return_value=["claude"]), \
                mock.patch("scriba.ai.subprocess.run",
                           return_value=SimpleNamespace(returncode=0, stdout="ok", stderr="")) as run:
            notes._summary_call("fala", "", 5, pasta)
            notes._summarize_part("fala", 1, 2, 5, pasta)
        self.assertEqual([c.kwargs["cwd"] for c in run.call_args_list], [str(self.app)] * 2)
        env = {k.upper(): v for k, v in run.call_args.kwargs["env"].items()}
        self.assertEqual(env["NODEFAULTCURRENTDIRECTORYINEXEPATH"], "1")

    @unittest.skipUnless(sys.platform == "win32", "regra do Windows")
    def test_programa_da_pasta_atual_nao_e_achado(self):
        (self.tmp / "claude.exe").write_bytes(b"MZ")
        volta = os.getcwd()
        os.chdir(self.tmp)
        try:
            with mock.patch.dict(os.environ, {"PATH": str(self.app)}):
                self.assertIsNone(util.claude_command())
        finally:
            os.chdir(volta)


class PastaDeClientes(_Pastas):
    def test_pasta_que_e_atalho_e_pulada(self):
        trabalho, fora = self.tmp / "trabalho", self.tmp / "fora"
        for d in (trabalho / "cliente", fora):
            d.mkdir(parents=True)
            (d / "README.md").write_text("texto " + d.name, encoding="utf-8")
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(fora), str(trabalho / "outro"))
        else:
            (trabalho / "outro").symlink_to(fora, target_is_directory=True)
        self.assertEqual([r for r, _d in pasta_clientes.coletar(trabalho)], ["cliente"])

    def test_arquivo_que_e_atalho_e_pulado(self):
        segredo = self.tmp / ".env"
        segredo.write_text("CHAVE=abc", encoding="utf-8")
        cliente = self.tmp / "trabalho" / "cliente"
        cliente.mkdir(parents=True)
        (cliente / "CLAUDE.md").write_text("Padaria do bairro", encoding="utf-8")
        try:
            (cliente / "README.md").symlink_to(segredo)
        except OSError:
            self.skipTest("esta conta não cria atalho")
        itens = pasta_clientes.coletar(self.tmp / "trabalho")
        self.assertEqual([r for r, _d in itens], ["cliente"])
        self.assertIn("Padaria", itens[0][1])
        self.assertNotIn("abc", itens[0][1])


class ZipDeDiagnostico(_Pastas):
    NOMES = ("Padaria Sol", "padaria-sol", "Joana", "Marcelo", "Orçamento", "Contrato", "Fornada", "sk-abc", "Segredo")

    def test_nada_de_titulo_cliente_nome_ou_chave(self):
        logs = self.app / "logs"
        logs.mkdir()
        linhas = [
            "título da call: Orçamento Padaria Sol (16-34)",
            "clientes da call (16-34_Orçamento Padaria Sol): padaria-sol",
            "vocabulário: termos novos para revisar: Fornada",
            "ciclo invisível + reunião outra (Orçamento -> Contrato Joana) - dividindo a gravação",
            "gap de 9.0s, mas é a mesma reunião pelo título (Orçamento -> Contrato) - NÃO divido",
            "voz cadastrada: Joana",
            "voz reforçada: Marcelo (n=2)",
            "retenção: removida 16-34_Contrato Joana (31 dias)",
            "processamento de 16-34_2_Orçamento (rc=1):",
            "concluído 16-34_Contrato Joana -> C:\\x\\Notas\\2026-12-01_16-34_reuniao.md",
            "Traceback: C:\\temp\\scribadev\\gravacoes\\2026\\12\\01\\16-34_Contrato Joana\\mic.wav não abriu",
        ]
        (logs / "scriba.log").write_text(
            "\n".join(f"01/12/2026 16:40:00 INFO scriba: {l}" for l in linhas), encoding="utf-8")
        falha = self.gravacao(
            self.nova, status="failed", clientes=["padaria-sol"], speakers_mic=["Eu", "Joana"],
            speakers_recognized=["Marcelo"], title_marks=[{"at": "x", "title": "Contrato"}],
            streams={"mic": {"file": "mic.wav", "rate": 48000}})
        (falha / "process.log").write_text(
            "vocabulário de Padaria Sol no initial_prompt (80 caracteres)\n"
            "vozes no mic: Eu (30 s), Joana (12 s)\n"
            "call nova pelo título em 90s: Contrato -> C:\\g\\16-40 (fora do app: scribadev process <pasta>)\n"
            "vocabulário: 1 termo(s) novo(s) para revisar: Fornada\n", encoding="utf-8")
        (self.app / "config.toml").write_text(
            "[summary]\nopenai_api_key = 'sk-abc'\nmodel = 'x'\n[whisper]\nhotwords = 'Fornada'\n"
            "[output]\nexport_dir = 'D:\\Segredo'\nrecordings_dir = ''\n", encoding="utf-8")
        with mock.patch("pathlib.Path.home", return_value=self.tmp):
            destino = dg.export_zip(self.nova)
        with zipfile.ZipFile(destino) as z:
            tudo = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        for nome in self.NOMES:
            for arquivo, texto in tudo.items():
                self.assertNotIn(nome, texto, f"{nome} em {arquivo}")
        # o que o suporte usa continua lá
        log = tudo["logs/scriba.log"]
        self.assertIn("(rc=1)", log)
        self.assertIn("(31 dias)", log)
        self.assertIn("mic.wav não abriu", log)
        self.assertIn("2026-12-01_16-34_reuniao.md", log)
        self.assertIn("48000", tudo["reuniao_com_falha/meta.json"])
        self.assertIn("model = 'x'", tudo["config.redacted.toml"])
        self.assertIn("recordings_dir = ''", tudo["config.redacted.toml"])


class TextoDeForaNaTela(unittest.TestCase):
    IMG = '<img src="file://servidor/x.png">'

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.qt = QApplication.instance() or QApplication([])

    def test_markdown_sem_imagem_nem_tag(self):
        from PySide6.QtGui import QTextDocument

        from scriba.qt import widgets

        md = f"# Ata\n\n**negrito** [site](https://x.test)\n\n![a](file://servidor/x.png)\n\n{self.IMG}\n\n![r][ref]\n\n[ref]: file://servidor/y.png"
        doc = QTextDocument()
        doc.setMarkdown(md)
        self.assertIn("<img", doc.toHtml())
        doc.setMarkdown(widgets.safe_markdown(md))
        self.assertNotIn("<img", doc.toHtml())
        self.assertIn("https://x.test", doc.toHtml())
        self.assertIn("negrito", doc.toPlainText())

    def test_rotulo_e_tooltip_mostram_o_texto(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget

        from scriba.qt import widgets

        self.assertEqual(widgets.plain_label(self.IMG).textFormat(), Qt.PlainText)
        w = QWidget()
        widgets.add_tooltip(w, self.IMG)
        self.assertNotIn("<img", w.toolTip())
        widgets.add_tooltip(w, "Abrir a nota")
        self.assertEqual(w.toolTip(), "Abrir a nota")

    def test_link_so_de_site_e_email(self):
        from scriba.qt import widgets

        with mock.patch("PySide6.QtGui.QDesktopServices.openUrl") as abrir:
            for ruim in ("file:///C:/x.exe", "file://servidor/x.exe", "ms-settings:", "javascript:1"):
                widgets.open_link(ruim)
            abrir.assert_not_called()
            for bom in ("https://x.test", "http://x.test", "mailto:a@x.test"):
                widgets.open_link(bom)
            self.assertEqual(abrir.call_count, 3)


if __name__ == "__main__":
    unittest.main()
