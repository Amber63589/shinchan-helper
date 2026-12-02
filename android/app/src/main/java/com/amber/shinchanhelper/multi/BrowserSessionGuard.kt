package com.amber.shinchanhelper.multi

/** Binds one explicitly started automation session to exactly one foreground browser. */
class BrowserSessionGuard(private val supportedPackages: Set<String>) {
    var boundPackage: String? = null
        private set

    fun bind(packageName: String?): Boolean {
        if (packageName == null || packageName !in supportedPackages) return false
        boundPackage = packageName
        return true
    }

    fun allows(packageName: String?): Boolean = boundPackage != null && packageName == boundPackage

    fun clear() { boundPackage = null }
}
