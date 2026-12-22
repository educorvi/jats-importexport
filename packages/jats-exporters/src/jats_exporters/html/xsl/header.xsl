<?xml version="1.0"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">

    <xsl:template name="make-header">
        <xsl:param name="front-node" select="front"/>
        <div class="article-header">
            <!-- Article ID -->
            <xsl:variable name="article-id" select="normalize-space(string($front-node/article-meta/article-id))" />
            <xsl:if test="$article-id">
                <p class="article-id">
                    <xsl:value-of select="$article-id"/>
                </p>
            </xsl:if>
            <!-- Journal Subtitle -->
            <xsl:variable name="journal-subtitle" select="normalize-space(string($front-node/journal-meta/journal-title-group/journal-subtitle))" />
            <xsl:if test="$journal-subtitle">
                <p class="journal-subtitle">
                    <xsl:value-of select="$journal-subtitle"/>
                </p>
            </xsl:if>
            <!-- Article Title -->
            <xsl:variable name="article-title" select="normalize-space(string($front-node/article-meta/title-group/article-title))" />
            <xsl:if test="$article-title">
                <h1 class="article-title">
                    <xsl:value-of select="$article-title"/>
                </h1>
            </xsl:if>
            <!-- Article Subtitle - only the first subtitle element is considered -->
            <xsl:variable name="article-subtitle" select="normalize-space(string($front-node/article-meta/title-group/subtitle[1]))" />
            <xsl:if test="$article-subtitle">
                <h2 class="article-subtitle">
                    <xsl:value-of select="$article-subtitle"/>
                </h2>
            </xsl:if>
            <!-- Pub Dates -->
            <xsl:variable name="issue-date" select="$front-node/article-meta/pub-date[@date-type='Ausgabedatum'][1] | $front-node/article-meta/pub-date[not(@date-type) and not(../pub-date[@date-type='Ausgabedatum'])][1]" />
            <xsl:variable name="has-issue-date" select="boolean($issue-date[normalize-space(day) or normalize-space(month) or normalize-space(year)])" />
            <xsl:variable name="revision-date" select="$front-node/article-meta/pub-date[@date-type='AktualisierteFassung'][1]" />
            <xsl:variable name="has-revision-date" select="boolean($revision-date[normalize-space(day) or normalize-space(month) or normalize-space(year)])" />
            <xsl:if test="$has-issue-date or $has-revision-date">
                <p class="pub-dates">
                    <xsl:if test="$has-issue-date">
                        <span>Vom
                        <xsl:for-each select="$issue-date">
                            <xsl:call-template name="format-date"/>
                        </xsl:for-each>
                        </span>
                    </xsl:if>
                    <xsl:if test="$has-issue-date and $has-revision-date">
                        <span aria-hidden="true"> &#x2022; </span>
                    </xsl:if>
                    <xsl:if test="$has-revision-date">
                        <span>In der Fassung vom
                        <xsl:for-each select="$revision-date">
                            <xsl:call-template name="format-date"/>
                        </xsl:for-each>
                        </span>
                    </xsl:if>
                </p>
            </xsl:if>
            <!-- DGUV Hint -->
            <xsl:variable name="has-dguv-hint-title" select="normalize-space(string($front-node/article-meta/custom-meta-group/custom-meta[meta-name='dguv-hint-title']/meta-value)) != ''" />
            <xsl:variable name="has-dguv-hint-text" select="normalize-space(string($front-node/article-meta/custom-meta-group/custom-meta[meta-name='dguv-hint-text']/meta-value)) != ''" />
            <xsl:variable name="has-dguv-hint" select="$has-dguv-hint-title or $has-dguv-hint-text" />
            <xsl:variable name="dguv-hint-level" select="normalize-space(string($front-node/article-meta/custom-meta-group/custom-meta[meta-name='dguv-hint-level']/meta-value))" />
            <xsl:if test="$has-dguv-hint">
                <div class="dguv-hint">
                    <xsl:attribute name="data-hint-level">
                        <xsl:choose>
                            <xsl:when test="$dguv-hint-level != ''">
                                <xsl:value-of select="$dguv-hint-level"/>
                            </xsl:when>
                            <xsl:otherwise>
                                <xsl:text>info</xsl:text>
                            </xsl:otherwise>
                        </xsl:choose>
                    </xsl:attribute>
                    <xsl:if test="$has-dguv-hint-title">
                        <h2 class="dguv-hint-title">
                            <xsl:value-of select="$front-node/article-meta/custom-meta-group/custom-meta[meta-name='dguv-hint-title']/meta-value"/>
                        </h2>
                    </xsl:if>
                    <xsl:if test="$has-dguv-hint-text">
                        <p class="dguv-hint-text">
                            <xsl:value-of select="$front-node/article-meta/custom-meta-group/custom-meta[meta-name='dguv-hint-text']/meta-value"/>
                        </p>
                    </xsl:if>
                </div>
            </xsl:if>
        </div>
    </xsl:template>

</xsl:stylesheet>
