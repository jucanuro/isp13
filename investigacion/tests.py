import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Asesor, Autor, PalabraClave, Tesis
from .views import _faltantes_publicacion, _faltantes_validacion


PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"

MEDIA_TMP = tempfile.mkdtemp()


@override_settings(
    MEDIA_ROOT=MEDIA_TMP,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
)
class ExoneracionDocumentosTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            "admin", password="x", is_staff=True
        )
        self.normal = User.objects.create_user(
            "biblio", password="x"
        )
        self.tesis = Tesis.objects.create(titulo="Tesis de prueba")

    def _post_datos(self, **extra):
        datos = {
            "tesis_id_hidden": self.tesis.pk,
            "finalizar_registro": "1",
            "titulo": "Tesis de prueba",
            "resumen": "Resumen",
        }
        datos.update(extra)
        return datos

    def test_staff_registra_sin_pdf(self):
        self.client.force_login(self.staff)
        respuesta = self.client.post(
            reverse("investigacion:registrar_tesis"),
            self._post_datos(
                exoneracion_presente="1",
                exonerar_documentos="1",
            ),
        )
        self.assertEqual(respuesta.status_code, 302)
        self.tesis.refresh_from_db()
        self.assertTrue(self.tesis.exonerar_documentos)
        self.assertEqual(
            self.tesis.exoneracion_autorizada_por, self.staff
        )
        self.assertIsNotNone(self.tesis.fecha_exoneracion)

    def test_usuario_no_staff_no_puede_exonerar(self):
        self.client.force_login(self.normal)
        self.client.post(
            reverse("investigacion:registrar_tesis"),
            self._post_datos(
                exoneracion_presente="1",
                exonerar_documentos="1",
            ),
        )
        self.tesis.refresh_from_db()
        self.assertFalse(self.tesis.exonerar_documentos)

    def test_sin_exoneracion_el_pdf_sigue_siendo_obligatorio(self):
        self.client.force_login(self.normal)
        self.client.post(
            reverse("investigacion:registrar_tesis"),
            self._post_datos(),
        )
        self.tesis.refresh_from_db()
        self.assertNotEqual(self.tesis.resumen, "Resumen")

    def test_faltantes_omiten_documentos_si_esta_exonerada(self):
        self.tesis.exonerar_documentos = True
        self.tesis.save()
        faltantes = _faltantes_validacion(self.tesis) + _faltantes_publicacion(self.tesis)
        for documento in [
            "Archivo PDF de la tesis",
            "Constancia de originalidad",
            "Reporte Turnitin",
            "Documento de autorización de publicación",
        ]:
            self.assertNotIn(documento, faltantes)

        self.tesis.exonerar_documentos = False
        self.tesis.save()
        self.assertIn(
            "Documento de autorización de publicación",
            _faltantes_publicacion(self.tesis),
        )


@override_settings(
    MEDIA_ROOT=MEDIA_TMP,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
)
class RepositorioPublicoTests(TestCase):
    def setUp(self):
        self.tesis = Tesis.objects.create(
            titulo="Estrategias lúdicas",
            resumen="Resumen de prueba",
            estado="publicado",
            archivo_pdf=SimpleUploadedFile(
                "tesis.pdf", PDF_BYTES, content_type="application/pdf"
            ),
        )

    def test_listado_enlaza_a_la_ficha_y_no_al_pdf(self):
        respuesta = self.client.get(
            reverse("investigacion:repositorio_publico")
        )
        url_detalle = reverse(
            "investigacion:detalle_tesis", args=[self.tesis.uuid]
        )
        self.assertContains(respuesta, url_detalle)
        self.assertNotContains(respuesta, self.tesis.archivo_pdf.url)

    def test_ficha_ofrece_descarga(self):
        respuesta = self.client.get(
            reverse("investigacion:detalle_tesis", args=[self.tesis.uuid])
        )
        self.assertContains(
            respuesta,
            reverse("investigacion:descargar_tesis", args=[self.tesis.uuid]),
        )

    def test_descarga_como_adjunto(self):
        respuesta = self.client.get(
            reverse("investigacion:descargar_tesis", args=[self.tesis.uuid])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("attachment", respuesta["Content-Disposition"])

    def test_ficha_sin_pdf_no_falla(self):
        sin_pdf = Tesis.objects.create(
            titulo="Sin PDF",
            estado="publicado",
            exonerar_documentos=True,
        )
        respuesta = self.client.get(
            reverse("investigacion:detalle_tesis", args=[sin_pdf.uuid])
        )
        self.assertContains(respuesta, "Documento no disponible")
        respuesta = self.client.get(
            reverse("investigacion:descargar_tesis", args=[sin_pdf.uuid])
        )
        self.assertEqual(respuesta.status_code, 404)
