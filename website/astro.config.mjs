// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';

export default defineConfig({
	site: 'https://dbt-rehost.camillelebrun.fr',
	integrations: [
		// Before Starlight, or the diagrams are shown as code.
		mermaid({ autoTheme: true }),
		starlight({
			title: 'dbt-rehost',
			social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/camlebrun/dbt-rehost' }],
			sidebar: [
				{ label: 'Start here', items: ['start/getting-started', 'start/how-it-works'] },
				{ label: 'Guides', items: ['guides/configuration', 'guides/reports'] },
				{
					label: 'Reference',
					items: ['commands', 'promise-95', 'limits', 'arbitration', 'architecture', 'custom-macros', 'verification'].map(
						(page) => `reference/${page}`,
					),
				},
				{ label: 'Decisions', collapsed: true, items: [{ autogenerate: { directory: 'decisions' } }] },
			],
		}),
	],
});
