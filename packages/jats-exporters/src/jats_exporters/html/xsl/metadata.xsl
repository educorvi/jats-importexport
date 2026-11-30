<?xml version="1.0"?>
<xsl:stylesheet version="1.0"
                xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
                xmlns:xlink="http://www.w3.org/1999/xlink"
                exclude-result-prefixes="xlink">

    <xsl:template name="make-metadata">
        <xsl:param name="front-node" select="front"/>
        <dl class="article-metadata">
            <!-- Fachbereich -->
            <xsl:variable name="fachbereich" select="$front-node/article-meta/custom-meta-group/custom-meta[meta-name='Fachbereich']/meta-value" />
            <xsl:if test="$fachbereich">
                <div class="meta meta-row" data-meta-field="fachbereich">
                    <dt class="metadata-title">Fachbereich: </dt>
                    <dd><xsl:value-of select="$fachbereich"/></dd>
                </div>
            </xsl:if>
            <!-- Sachgebiet -->
            <xsl:variable name="sachgebiet" select="$front-node/article-meta/custom-meta-group/custom-meta[meta-name='Sachgebiet']/meta-value" />
            <xsl:if test="$sachgebiet">
                <div class="meta meta-row" data-meta-field="sachgebiet">
                    <dt class="metadata-title">Sachgebiet: </dt>
                    <dd><xsl:value-of select="$sachgebiet"/></dd>
                </div>
            </xsl:if>
            <!-- Dokument-URI -->
            <xsl:variable name="document-uri" select="$front-node/article-meta/ext-link | $front-node/article-meta/uri | $front-node/article-meta/self-uri" />
            <xsl:if test="$document-uri">
                <div class="meta meta-row" data-meta-field="document-uri">
                    <dt class="visually-hidden">Publikation</dt>
                    <dd>
                        <a>
                            <xsl:for-each select="$document-uri[1]">
                                <xsl:call-template name="assign-href"/>
                            </xsl:for-each>
                            DGUV Medien
                        </a>
                    </dd>
                </div>
            </xsl:if>
            <!-- Related articles -->
            <xsl:variable name="related-articles"
                        select="$front-node/article-meta/related-article[normalize-space(string(@xlink:href))][@related-article-type='companion']" />
            <xsl:if test="$related-articles">
                <div class="meta meta-col" data-meta-field="related-articles">
                    <dt class="metadata-title">Verwandte Artikel</dt>
                    <dd>
                        <ul role="list">
                            <xsl:for-each select="$related-articles">
                                <li>
                                    <a>
                                        <xsl:call-template name="assign-href"/>
                                        <xsl:choose>
                                            <xsl:when test="normalize-space(string(.))">
                                                <xsl:apply-templates/>
                                            </xsl:when>
                                            <xsl:otherwise>
                                                <xsl:value-of select="@xlink:href"/>
                                            </xsl:otherwise>
                                        </xsl:choose>
                                    </a>
                                </li>
                            </xsl:for-each>
                        </ul>
                    </dd>
                </div>
            </xsl:if>
            <!-- Translations -->
            <xsl:variable name="related-articles-translations"
                        select="$front-node/article-meta/related-article[normalize-space(string(@xlink:href))][@related-article-type='translated-article']" />
            <xsl:if test="$related-articles-translations">
                <div class="meta meta-col" data-meta-field="related-articles">
                    <dt class="metadata-title">Sprachvarianten</dt>
                    <dd>
                        <ul role="list">
                            <xsl:for-each select="$related-articles-translations">
                                <li>
                                    <a>
                                        <xsl:call-template name="assign-href"/>
                                        <xsl:choose>
                                            <xsl:when test="normalize-space(string(@xml:lang))">
                                                <xsl:call-template name="language-name-de">
                                                    <xsl:with-param name="lang" select="@xml:lang"/>
                                                </xsl:call-template>
                                            </xsl:when>
                                            <xsl:when test="normalize-space(string(.))">
                                                <xsl:apply-templates/>
                                            </xsl:when>
                                            <xsl:otherwise>
                                                <xsl:value-of select="@xlink:href"/>
                                            </xsl:otherwise>
                                        </xsl:choose>
                                    </a>
                                </li>
                            </xsl:for-each>
                        </ul>
                    </dd>
                </div>
            </xsl:if>
        </dl>
    </xsl:template>

</xsl:stylesheet>
