"""Testes de scriba.updates: parsing/comparação de versão + leitura do manifesto.

Rede (Gist) e git NÃO são tocados — só a lógica pura e o manifesto com _http_json
stubado. Roda sem dependências: python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriba import updates as up  # noqa: E402


def _bump(v: str) -> str:
    a, b, c = up._parse_ver(v)
    return f"{a}.{b}.{c + 1}"


class ParseVerTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(up._parse_ver("1.2.3"), (1, 2, 3))
        self.assertEqual(up._parse_ver("v0.2.0"), (0, 2, 0))
        self.assertEqual(up._parse_ver("ScribaDev v10.20.30 rc"), (10, 20, 30))

    def test_invalidos(self):
        self.assertIsNone(up._parse_ver("sem versao"))
        self.assertIsNone(up._parse_ver(None))
        self.assertIsNone(up._parse_ver("1.2"))  # incompleto


class IsNewerTests(unittest.TestCase):
    def test_maior(self):
        self.assertTrue(up._is_newer("0.2.0", "0.3.0"))
        self.assertTrue(up._is_newer("0.2.0", "v0.2.1"))
        self.assertTrue(up._is_newer("0.9.0", "0.10.0"))  # numérico, não lexical
        self.assertTrue(up._is_newer("1.0.0", "2.0.0"))

    def test_nao_maior(self):
        self.assertFalse(up._is_newer("0.2.0", "0.2.0"))  # igual
        self.assertFalse(up._is_newer("0.2.0", "0.1.9"))  # menor
        self.assertFalse(up._is_newer("0.10.0", "0.9.0"))  # numérico
        self.assertFalse(up._is_newer("0.2.0", None))
        self.assertFalse(up._is_newer(None, "0.3.0"))
        self.assertFalse(up._is_newer("0.2.0", "lixo"))


class ScribaFishTests(unittest.TestCase):
    """O aviso olha o main do ScribaFish pelo git (01/12): o manifesto do Allan avisava
    as versões DELE, com o "Baixar" levando ao instalador dele."""

    def _git(self, fetch_rc=0, count="3", count_rc=0):
        from unittest import mock

        chamadas = []

        def fake(root, *args, timeout=120):
            chamadas.append(args)
            if args[0] == "fetch":
                return mock.Mock(returncode=fetch_rc, stdout="", stderr="sem rede")
            return mock.Mock(returncode=count_rc, stdout=count + "\n", stderr="")
        return fake, chamadas

    def _com(self, fake, root=Path(".")):
        from unittest import mock

        return [mock.patch.object(up, "_git", fake), mock.patch.object(up, "repo_root", return_value=root)]

    def _rodar(self, fn, fake, root=Path(".")):
        ps = self._com(fake, root)
        for p in ps:
            p.start()
        try:
            return fn()
        finally:
            for p in ps:
                p.stop()

    def test_conta_os_commits_do_main_do_scribafish(self):
        fake, chamadas = self._git(count="3")
        self.assertEqual(self._rodar(up.mudancas_novas, fake), 3)
        self.assertEqual(chamadas[0][:3], ("fetch", "--quiet", "origin"))
        self.assertIn("main", chamadas[0])
        self.assertEqual(chamadas[1], ("rev-list", "--count", "HEAD..origin/main"))
        self.assertEqual(self._rodar(up.update_available, fake), "3 mudanças novas no ScribaFish")

    def test_em_dia_nao_avisa(self):
        fake, _ = self._git(count="0")
        self.assertEqual(self._rodar(up.mudancas_novas, fake), 0)
        self.assertIsNone(self._rodar(up.update_available, fake))

    def test_sem_rede_ou_sem_git_vira_none(self):
        fake, _ = self._git(fetch_rc=1)
        self.assertIsNone(self._rodar(up.mudancas_novas, fake))
        self.assertIsNone(self._rodar(up.update_available, fake))
        self.assertIsNone(self._rodar(up.mudancas_novas, fake, root=None))

    def test_rotulo(self):
        self.assertEqual(up.rotulo(1), "1 mudança nova no ScribaFish")
        self.assertEqual(up.rotulo(2), "2 mudanças novas no ScribaFish")

    def test_nao_consulta_mais_o_allan(self):
        self.assertEqual(up.REPO, "L-Peixe/ScribaFish")
        self.assertEqual(up.download_url(), "https://github.com/L-Peixe/ScribaFish")
        self.assertFalse(hasattr(up, "MANIFEST_URL"))


class FrozenInstallTests(unittest.TestCase):
    def test_is_frozen_install(self):
        self.assertFalse(up.is_frozen_install())  # rodando do fonte
        sys.frozen = True
        try:
            self.assertTrue(up.is_frozen_install())
        finally:
            del sys.frozen

    def test_apply_em_instalacao_congelada_instrui_instalador(self):
        """Congelado não tem git: apply_git_update explica baixar o instalador novo
        (dados preservados) em vez da mensagem genérica de ZIP."""
        orig_root = up.repo_root
        sys.frozen = True
        try:
            up.repo_root = lambda: None
            ok, msg = up.apply_git_update()
            self.assertFalse(ok)
            self.assertIn("instalador", msg)
            self.assertIn("preservados", msg)
        finally:
            del sys.frozen
            up.repo_root = orig_root


@unittest.skipUnless(sys.platform == "win32", "launcher pythonw/pythonww e paths C:\\ são do Windows")
class PipInterpreterTests(unittest.TestCase):
    """Regressão do launcher 'pythonww.exe': o auto-update JAMAIS pode rodar o pip pelo
    pythonw.exe. Sob a bandeja sys.executable é o pythonw.exe e o distlib gera o
    scribadev-tray.exe com replace 'python'->'pythonw', virando pythonww.exe (inexistente)
    -> "Unable to create process using ...\\pythonww.exe" ao abrir pelo atalho."""

    def test_pythonw_cai_no_python_irmao(self):
        got = up._pip_interpreter(r"C:\ScribaDev\venv\Scripts\pythonw.exe", exists=lambda p: True)
        self.assertEqual(Path(got).name, "python.exe")

    def test_pythonw_sem_irmao_mantem_original(self):  # não inventa caminho inexistente
        exe = r"C:\ScribaDev\venv\Scripts\pythonw.exe"
        self.assertEqual(up._pip_interpreter(exe, exists=lambda p: False), exe)

    def test_python_normal_inalterado(self):
        exe = r"C:\ScribaDev\venv\Scripts\python.exe"
        self.assertEqual(up._pip_interpreter(exe, exists=lambda p: True), exe)

    def test_case_insensitive(self):  # Windows: PythonW.EXE também é o caso ruim
        got = up._pip_interpreter(r"C:\v\Scripts\PythonW.EXE", exists=lambda p: True)
        self.assertEqual(Path(got).name, "python.exe")


class DescribeTests(unittest.TestCase):
    def test_na_tag(self):
        self.assertEqual(up._describe_to_str("v0.3.0", "v0.3.0"), "v0.3.0")

    def test_commits_depois_da_tag(self):
        self.assertEqual(up._describe_to_str("v0.3.0-3-g9cba847", "v0.3.0"),
                         "v0.3.0 · +3 · 9cba847")

    def test_modificado(self):
        self.assertEqual(up._describe_to_str("v0.3.0-3-g9cba847-dirty", "v0.3.0"),
                         "v0.3.0 · +3 · 9cba847 (modificado)")

    def test_so_hash_sem_tag(self):
        self.assertEqual(up._describe_to_str("9cba847", "v0.3.0"), "v0.3.0 · 9cba847")

    def test_vazio(self):
        self.assertEqual(up._describe_to_str("", "v0.3.0"), "v0.3.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
