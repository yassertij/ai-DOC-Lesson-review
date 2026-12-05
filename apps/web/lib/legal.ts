/** Privacy policy and legal notice (spec §11.6). Text in [BRACKETS] must be filled in before launch. */
type Doc = { title: string; updated: string; sections: [string, string[]][] };
type Pages = { privacy: Doc; legal: Doc };

export const LEGAL: Record<"fr" | "ar" | "en", Pages> = {
  fr: {
    privacy: {
      title: "Politique de confidentialité", updated: "Dernière mise à jour : [DATE]",
      sections: [
        ["Responsable du traitement", ["[NOM DE L'OPÉRATEUR], [ADRESSE]. Contact : [E-MAIL DE CONTACT]."]],
        ["Données traitées", [
          "Compte : adresse e-mail, nom (facultatif), langue, fuseau horaire, mot de passe (stocké uniquement sous forme de hachage Argon2id).",
          "Contenus : les documents que vous importez, le texte qui en est extrait, vos conversations, cours, exercices, réponses, flashcards et plannings.",
          "Clés API de vos fournisseurs IA, chiffrées (AES-256-GCM) avec une clé maîtresse conservée hors de la base de données.",
          "Journaux techniques : connexions, actions de sécurité et utilisation des fournisseurs IA (jetons, coût estimé), sans le contenu de vos documents."]],
        ["Finalités et base légale", ["Fournir le service que vous demandez (exécution du contrat) et en assurer la sécurité (intérêt légitime). Aucune publicité, aucune revente, aucun profilage commercial."]],
        ["Fournisseurs IA externes", [
          "DOCUAI n'utilise que les fournisseurs et les clés que vous configurez. Lorsqu'une tâche l'exige, des extraits de vos documents sont envoyés au fournisseur choisi, uniquement après votre consentement explicite pour ce fournisseur. Ces fournisseurs appliquent leurs propres conditions.",
          "DOCUAI ne bascule jamais vers un autre fournisseur sans votre choix."]],
        ["Hébergement et sécurité", ["Les données sont hébergées chez [HÉBERGEUR], [PAYS]. Fichiers chiffrés au repos, connexions HTTPS, isolation stricte entre comptes."]],
        ["Durées de conservation", [
          "Document supprimé : fichiers, fragments et vecteurs supprimés immédiatement.",
          "Compte supprimé : délai de grâce de 30 jours (une reconnexion annule la suppression), puis effacement définitif ; les sauvegardes sont écrasées sous 35 jours.",
          "Journaux techniques : 90 jours. Exports : disponibles 24 heures."]],
        ["Vos droits", ["Accès et portabilité (export ZIP depuis Paramètres), rectification, effacement (suppression du compte depuis Paramètres), opposition et limitation. Pour toute demande : [E-MAIL DE CONTACT]. Vous pouvez saisir l'autorité de protection des données compétente ([AUTORITÉ])."]],
        ["Cookies", ["Un seul cookie, strictement nécessaire : le cookie de session (HttpOnly, Secure, SameSite). Aucun cookie de mesure d'audience ni de publicité."]],
      ],
    },
    legal: {
      title: "Mentions légales", updated: "Dernière mise à jour : [DATE]",
      sections: [
        ["Éditeur", ["[NOM DE L'OPÉRATEUR], [FORME JURIDIQUE], [ADRESSE]. [NUMÉRO D'IMMATRICULATION]. Contact : [E-MAIL DE CONTACT]."]],
        ["Directeur de la publication", ["[NOM DU DIRECTEUR DE LA PUBLICATION]"]],
        ["Hébergement", ["[HÉBERGEUR], [ADRESSE DE L'HÉBERGEUR]."]],
        ["Propriété intellectuelle", ["Vous restez propriétaire des documents que vous importez et des contenus générés à partir d'eux. Le logiciel DOCUAI est publié sous [LICENCE]."]],
      ],
    },
  },
  en: {
    privacy: {
      title: "Privacy policy", updated: "Last updated: [DATE]",
      sections: [
        ["Controller", ["[OPERATOR NAME], [ADDRESS]. Contact: [CONTACT EMAIL]."]],
        ["Data we process", [
          "Account: email address, name (optional), language, time zone, password (stored only as an Argon2id hash).",
          "Content: the documents you upload, the text extracted from them, your conversations, courses, exercises, answers, flashcards and plans.",
          "API keys for your AI providers, encrypted (AES-256-GCM) with a master key kept outside the database.",
          "Technical logs: sign-ins, security actions and AI provider usage (tokens, estimated cost), never the content of your documents."]],
        ["Purposes and legal basis", ["Providing the service you ask for (contract) and keeping it secure (legitimate interest). No advertising, no data sale, no commercial profiling."]],
        ["External AI providers", [
          "DOCUAI only uses the providers and keys you configure. When a task needs it, passages of your documents are sent to the chosen provider, only after your explicit consent for that provider. Those providers apply their own terms.",
          "DOCUAI never switches to another provider without your choice."]],
        ["Hosting and security", ["Data is hosted by [HOSTING PROVIDER], [COUNTRY]. Files are encrypted at rest, connections use HTTPS, accounts are strictly isolated."]],
        ["Retention", [
          "Deleted document: files, chunks and vectors are removed immediately.",
          "Deleted account: 30-day grace period (signing in again cancels it), then permanent erasure; backups are overwritten within 35 days.",
          "Technical logs: 90 days. Exports: available for 24 hours."]],
        ["Your rights", ["Access and portability (ZIP export in Settings), rectification, erasure (account deletion in Settings), objection and restriction. Requests: [CONTACT EMAIL]. You may complain to your data protection authority ([AUTHORITY])."]],
        ["Cookies", ["One strictly necessary cookie only: the session cookie (HttpOnly, Secure, SameSite). No analytics or advertising cookies."]],
      ],
    },
    legal: {
      title: "Legal notice", updated: "Last updated: [DATE]",
      sections: [
        ["Publisher", ["[OPERATOR NAME], [LEGAL FORM], [ADDRESS]. [REGISTRATION NUMBER]. Contact: [CONTACT EMAIL]."]],
        ["Publication director", ["[PUBLICATION DIRECTOR NAME]"]],
        ["Hosting", ["[HOSTING PROVIDER], [HOSTING PROVIDER ADDRESS]."]],
        ["Intellectual property", ["You keep ownership of the documents you upload and of the content generated from them. The DOCUAI software is published under [LICENSE]."]],
      ],
    },
  },
  ar: {
    privacy: {
      title: "سياسة الخصوصية", updated: "آخر تحديث: [DATE]",
      sections: [
        ["المسؤول عن المعالجة", ["[OPERATOR NAME]، [ADDRESS]. للتواصل: [CONTACT EMAIL]."]],
        ["البيانات المعالجة", [
          "الحساب: البريد الإلكتروني، الاسم (اختياري)، اللغة، المنطقة الزمنية، كلمة المرور (تُخزَّن فقط كتجزئة Argon2id).",
          "المحتوى: المستندات التي ترفعها، والنص المستخرج منها، ومحادثاتك ودوراتك وتمارينك وإجاباتك وبطاقاتك وخططك.",
          "مفاتيح API لمزوّدي الذكاء الاصطناعي، مشفّرة (AES-256-GCM) بمفتاح رئيسي محفوظ خارج قاعدة البيانات.",
          "السجلات التقنية: تسجيلات الدخول والإجراءات الأمنية واستخدام المزوّدين (الرموز والتكلفة التقديرية)، دون محتوى مستنداتك."]],
        ["الأغراض والأساس القانوني", ["تقديم الخدمة التي تطلبها (العقد) وتأمينها (المصلحة المشروعة). لا إعلانات ولا بيع للبيانات ولا تنميط تجاري."]],
        ["مزوّدو الذكاء الاصطناعي الخارجيون", [
          "لا يستخدم DOCUAI إلا المزوّدين والمفاتيح التي تضبطها. عند الحاجة تُرسَل مقاطع من مستنداتك إلى المزوّد المختار، وذلك فقط بعد موافقتك الصريحة على هذا المزوّد. ويطبّق هؤلاء المزوّدون شروطهم الخاصة.",
          "لا ينتقل DOCUAI أبدًا إلى مزوّد آخر دون اختيارك."]],
        ["الاستضافة والأمان", ["تُستضاف البيانات لدى [HOSTING PROVIDER]، [COUNTRY]. الملفات مشفّرة، والاتصالات عبر HTTPS، والحسابات معزولة تمامًا."]],
        ["مدة الاحتفاظ", [
          "المستند المحذوف: تُحذف الملفات والمقاطع والمتجهات فورًا.",
          "الحساب المحذوف: مهلة 30 يومًا (تسجيل الدخول يلغي الحذف)، ثم محو نهائي؛ وتُستبدل النسخ الاحتياطية خلال 35 يومًا.",
          "السجلات التقنية: 90 يومًا. ملفات التصدير: متاحة 24 ساعة."]],
        ["حقوقك", ["الوصول وقابلية النقل (تصدير ZIP من الإعدادات)، والتصحيح، والمحو (حذف الحساب من الإعدادات)، والاعتراض والتقييد. للطلبات: [CONTACT EMAIL]. يمكنك تقديم شكوى إلى سلطة حماية البيانات ([AUTHORITY])."]],
        ["ملفات تعريف الارتباط", ["ملف واحد ضروري فقط: ملف الجلسة (HttpOnly وSecure وSameSite). لا ملفات للتحليلات أو الإعلانات."]],
      ],
    },
    legal: {
      title: "الإشعار القانوني", updated: "آخر تحديث: [DATE]",
      sections: [
        ["الناشر", ["[OPERATOR NAME]، [LEGAL FORM]، [ADDRESS]. [REGISTRATION NUMBER]. للتواصل: [CONTACT EMAIL]."]],
        ["مدير النشر", ["[PUBLICATION DIRECTOR NAME]"]],
        ["الاستضافة", ["[HOSTING PROVIDER]، [HOSTING PROVIDER ADDRESS]."]],
        ["الملكية الفكرية", ["تبقى مالكًا للمستندات التي ترفعها وللمحتوى المُنشأ منها. برنامج DOCUAI منشور بموجب [LICENSE]."]],
      ],
    },
  },
};

/** Splits text so [PLACEHOLDERS] can be highlighted. */
export const parts = (s: string) => s.split(/(\[[^\]]+\])/).filter(Boolean);
